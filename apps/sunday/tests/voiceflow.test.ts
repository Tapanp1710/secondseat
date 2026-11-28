import { describe, expect, it } from 'vitest';
import { currentStep, flowState, openDecisions } from '../lib/flow';
import { joinResults, recognitionCtor, speechErrorText, speechLang, SPEECH_LANGS, tidy } from '../lib/speech';
import { factLabel, formatFigure } from '../lib/sunday';
import type { Decision } from '../lib/api';

const dec = (status: Decision['status'], applied: number | null = null) => ({ status, applied_order_id: applied }) as unknown as Decision;
const conv = (u: number, t: number, ds: Decision[]) => ({
  utterances: Array.from({ length: u }, (_, i) => ({ id: i })) as never, transactions: Array.from({ length: t }, (_, i) => ({ id: i })) as never, decisions: ds,
});

describe('counter workflow states', () => {
  it('nothing before any line', () => {
    const s = flowState(null);
    expect(Object.values(s).every((v) => !v)).toBe(true);
    expect(currentStep(s)).toBeNull();
  });
  it('a captured, understood conversation is not a proposed sale', () => {
    const s = flowState(conv(3, 1, []));
    expect(s).toMatchObject({ captured: true, understood: true, proposed: false, approved: false, applied: false });
    expect(currentStep(s)).toBe('understood');
  });
  it('a pending decision is proposed, not approved', () => {
    const s = flowState(conv(3, 1, [dec('pending')]));
    expect(s.proposed).toBe(true); expect(s.approved).toBe(false);
    expect(currentStep(s)).toBe('proposed');
  });
  it('only a confirmed decision with an order is applied', () => {
    expect(flowState(conv(3, 1, [dec('confirmed', null)])).applied).toBe(false);
    const s = flowState(conv(3, 1, [dec('confirmed', 7)]));
    expect(s.approved && s.applied).toBe(true);
    expect(currentStep(s)).toBe('applied');
  });
  it('rejected and stale decisions are not open and not applied', () => {
    const c = conv(2, 1, [dec('rejected'), dec('stale'), dec('needs_clarification')]);
    expect(openDecisions(c)).toHaveLength(1);
    expect(flowState(c).applied).toBe(false);
  });
});

describe('browser speech input helpers', () => {
  it('offers Telugu, Hindi and English (India) and falls back to Hindi', () => {
    expect(SPEECH_LANGS.map((l) => l.code)).toEqual(['te-IN', 'hi-IN', 'en-IN']);
    expect(speechLang('xx').code).toBe('hi-IN');
    expect(speechLang('te-IN').short).toBe('తెలుగు');
  });
  it('finds the constructor only where the browser has one', () => {
    expect(recognitionCtor(undefined)).toBeNull();
    expect(recognitionCtor({})).toBeNull();
    function R() { /* stub */ }
    expect(recognitionCtor({ webkitSpeechRecognition: R })).toBe(R);
  });
  it('separates settled text from the changing tail', () => {
    const r = (t: string, f: boolean) => Object.assign([{ transcript: t }], { isFinal: f });
    expect(joinResults([r('Aloo 3 kaadu,', true), r(' 4 kilo', false)])).toEqual({ final: 'Aloo 3 kaadu,', interim: '4 kilo' });
    expect(tidy('  a   b ')).toBe('a b');
    // separate final phrases are joined with a space even when the engine gives none (hi-IN does this)
    expect(joinResults([r('नमस्ते', true), r('जी', true)]).final).toBe('नमस्ते जी');
  });
  it('explains errors in plain words and stays quiet on a user abort', () => {
    expect(speechErrorText('not-allowed')).toMatch(/permission/i);
    expect(speechErrorText('aborted')).toBe('');
    expect(speechErrorText('weird')).toMatch(/weird/);
  });
});

describe('Ask figures', () => {
  it('shows money in rupees, never in paise', () => {
    expect(formatFigure({ value: 30400, unit: 'paise' })).toEqual({ value: '₹304', unit: '' });
    expect(formatFigure({ value: 5050, unit: 'paise' }).value).toBe('₹50.50');
  });
});

describe('analytics labels', () => {
  it('drops storage units that the value formatting already shows', () => {
    expect(factLabel('revenue_paise')).toBe('revenue');
    expect(factLabel('this_week_revenue_paise')).toBe('this week revenue');
    expect(factLabel('sold_milli')).toBe('sold');
    expect(factLabel('change_pct')).toBe('change pct');
    expect(factLabel('orders')).toBe('orders');
  });
});
