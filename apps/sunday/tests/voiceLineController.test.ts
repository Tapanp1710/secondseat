import { describe, expect, it, vi } from 'vitest';
import { formatElapsed, MIC_START_FAILED, VoiceLineController, type LevelMeterLike, type RecognitionWithAudio, type VoiceLineView } from '../lib/voiceLine';
import { speechErrorText } from '../lib/speech';

// MOCK speech recogniser and MOCK level meter: no real microphone or speech service is used.
class MockRecognition implements RecognitionWithAudio {
  static instances: MockRecognition[] = [];
  lang = ''; continuous = false; interimResults = false; maxAlternatives = 0;
  onresult: RecognitionWithAudio['onresult'] = null;
  onerror: RecognitionWithAudio['onerror'] = null;
  onend: RecognitionWithAudio['onend'] = null;
  onaudiostart: (() => void) | null = null;
  onstart: (() => void) | null = null;
  started = 0; stopped = 0; aborted = 0;
  constructor() { MockRecognition.instances.push(this); }
  start() { this.started++; }
  stop() { this.stopped++; }
  abort() { this.aborted++; }
  say(text: string, isFinal = true) {
    const r = Object.assign([{ transcript: text }], { isFinal });
    this.onresult?.({ resultIndex: 0, results: [r] });
  }
}

function mockMeter(): LevelMeterLike & { starts: number; stops: number } {
  return { starts: 0, stops: 0, start() { this.starts++; return Promise.resolve(true); }, stop() { this.stops++; }, level: () => 0.6 };
}

function setup() {
  MockRecognition.instances = [];
  const meters: ReturnType<typeof mockMeter>[] = [];
  let t = 1000;
  const views: VoiceLineView[] = [];
  const c = new VoiceLineController({
    recognition: () => MockRecognition,
    meter: () => { const m = mockMeter(); meters.push(m); return m; },
    now: () => t,
  }, (v) => views.push(v));
  return { c, meters, views, rec: () => MockRecognition.instances[MockRecognition.instances.length - 1], advance: (ms: number) => { t += ms; } };
}

describe('VoiceLineController (mock recogniser + mock meter)', () => {
  it('requests nothing on construct', () => {
    const { c, meters } = setup();
    expect(MockRecognition.instances).toHaveLength(0);
    expect(meters).toHaveLength(0);
    expect(c.phase).toBe('idle');
  });

  it('start -> requesting -> listening on audiostart; the meter starts only after audiostart', () => {
    const { c, meters, rec } = setup();
    c.lang = 'te-IN';
    expect(c.start()).toBe(true);
    expect(c.phase).toBe('requesting');
    expect(rec().started).toBe(1);
    expect(rec().lang).toBe('te-IN');
    expect(meters).toHaveLength(0);
    expect(c.level()).toBe(0);
    rec().onaudiostart!();
    expect(c.phase).toBe('listening');
    expect(meters).toHaveLength(1);
    expect(meters[0].starts).toBe(1);
    expect(c.level()).toBe(0.6);
    rec().onstart!(); // a second start event does not open another meter
    expect(meters).toHaveLength(1);
  });

  it('onstart is a fallback when the engine has no audiostart', () => {
    const { c, rec } = setup();
    c.start(); rec().onstart!();
    expect(c.phase).toBe('listening');
  });

  it('duplicate start while requesting or listening is ignored', () => {
    const { c, rec } = setup();
    c.start(); expect(c.start()).toBe(false);
    rec().onaudiostart!(); expect(c.start()).toBe(false);
    expect(MockRecognition.instances).toHaveLength(1);
  });

  it('not-allowed / service-not-allowed -> denied, mic released, typing still works', () => {
    for (const code of ['not-allowed', 'service-not-allowed']) {
      const { c, rec, meters } = setup();
      c.start();
      rec().onerror!({ error: code });
      expect(c.phase).toBe('denied');
      expect(c.view.error).toBe(speechErrorText(code));
      rec().onend!();
      expect(c.phase).toBe('denied');
      expect(meters).toHaveLength(0);
      c.edit('typed line');
      expect(c.view.text).toBe('typed line');
      expect(c.start()).toBe(true); // the user may retry
    }
  });

  it('other errors -> error phase with the speech error text; meter stopped', () => {
    const { c, rec, meters } = setup();
    c.start(); rec().onaudiostart!();
    rec().onerror!({ error: 'network' });
    expect(c.phase).toBe('error');
    expect(c.view.error).toBe(speechErrorText('network'));
    expect(meters[0].stops).toBe(1);
    expect(c.level()).toBe(0);
  });

  it('aborted is not an error', () => {
    const { c, rec } = setup();
    c.start(); rec().onaudiostart!();
    rec().onerror!({ error: 'aborted' });
    expect(c.phase).toBe('listening');
    expect(c.view.error).toBe('');
  });

  it('a recogniser that throws on start reports an error', () => {
    const { c } = setup();
    vi.spyOn(MockRecognition.prototype, 'start').mockImplementationOnce(() => { throw new Error('busy'); });
    expect(c.start()).toBe(false);
    expect(c.phase).toBe('error');
    expect(c.view.error).toBe(MIC_START_FAILED);
  });

  it('results fill the text; pause keeps it and releases the mic; resume appends to it', () => {
    const { c, rec, meters } = setup();
    c.start(); rec().onaudiostart!();
    rec().say('aloo 3 kilo', false);
    expect(c.view.interim).toBe('aloo 3 kilo');
    rec().say('aloo 3 kilo');
    expect(c.view.text).toBe('aloo 3 kilo');
    expect(c.view.viaMic).toBe(true);
    const first = rec();
    c.pause();
    expect(c.phase).toBe('paused');
    expect(first.stopped).toBe(1);
    expect(meters[0].stops).toBe(1);
    expect(c.level()).toBe(0);
    first.onend!();
    expect(c.phase).toBe('paused');
    expect(c.view.text).toBe('aloo 3 kilo');
    expect(c.resume()).toBe(true);
    expect(MockRecognition.instances).toHaveLength(2);
    rec().onaudiostart!();
    rec().say('aur pyaaz 2 kilo');
    expect(c.view.text).toBe('aloo 3 kilo aur pyaaz 2 kilo');
    first.say('late result of the old session'); // ignored
    expect(c.view.text).toBe('aloo 3 kilo aur pyaaz 2 kilo');
  });

  it('stop releases the mic and returns to idle, keeping the text', () => {
    const { c, rec, meters } = setup();
    c.start(); rec().onaudiostart!(); rec().say('chalo 38');
    c.stop();
    expect(c.phase).toBe('idle');
    expect(rec().stopped).toBe(1);
    expect(meters[0].stops).toBe(1);
    expect(c.view.text).toBe('chalo 38');
    rec().onend!();
    expect(c.phase).toBe('idle');
  });

  it('the recogniser ending on its own returns to idle and stops the meter', () => {
    const { c, rec, meters } = setup();
    c.start(); rec().onaudiostart!();
    rec().onend!();
    expect(c.phase).toBe('idle');
    expect(meters[0].stops).toBe(1);
  });

  it('editing while listening stops the mic and later results never overwrite the edit', () => {
    const { c, rec } = setup();
    c.start(); rec().onaudiostart!(); rec().say('aloo 3 kilo');
    c.edit('aloo 4 kilo');
    expect(c.phase).toBe('idle');
    expect(rec().stopped).toBe(1);
    rec().say('aloo 3 kilo something');
    expect(c.view.text).toBe('aloo 4 kilo');
    expect(c.view.viaMic).toBe(false);
  });

  it('dispose releases recognition and meter and emits nothing afterwards', () => {
    const { c, rec, meters, views } = setup();
    c.start(); rec().onaudiostart!();
    const n = views.length;
    c.dispose();
    expect(rec().aborted).toBe(1);
    expect(rec().onresult).toBeNull();
    expect(meters[0].stops).toBe(1);
    expect(c.level()).toBe(0);
    expect(c.start()).toBe(false);
    expect(views.length).toBe(n);
  });

  it('elapsed time counts listening only, across pause and resume; reset by a fresh start', () => {
    const { c, rec, advance } = setup();
    c.start(); advance(5000); // waiting for permission does not count
    rec().onaudiostart!(); advance(3000);
    expect(c.elapsedMs()).toBe(3000);
    c.pause(); advance(10_000);
    expect(c.elapsedMs()).toBe(3000);
    c.resume(); rec().onaudiostart!(); advance(2000);
    expect(c.elapsedMs()).toBe(5000);
    expect(formatElapsed(c.elapsedMs())).toBe('00:05');
    c.stop();
    c.start(); rec().onaudiostart!(); advance(1000);
    expect(c.elapsedMs()).toBe(1000);
    expect(formatElapsed(65_000)).toBe('01:05');
  });

  it('without browser speech recognition nothing starts', () => {
    const c = new VoiceLineController({ recognition: () => null });
    expect(c.supported()).toBe(false);
    expect(c.start()).toBe(false);
    expect(c.phase).toBe('idle');
  });
});
