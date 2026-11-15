# Generates the SYNTHESIZED demo recordings for the Sunday fallback demo (Windows, offline SAPI voices; no people recorded).
# Output: apps/sunday/public/demo/*.wav (gitignored: recordings are never committed).
#   shopkeeper_enrol.wav    the "shopkeeper" voice (Zira) reading a welcome, for voice enrolment
#   counter_clear.wav       customer (David) / shopkeeper (Zira): potatoes, 50 -> 60 -> 55, agreed at 55
#   counter_ambiguous.wav   rice, price never agreed (should become a pending decision with uncertainty)
# Usage: powershell -ExecutionPolicy Bypass -File scripts/make_demo_audio.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root 'apps/sunday/public/demo'
New-Item -ItemType Directory -Force $out | Out-Null
Add-Type -AssemblyName System.Speech
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)

function Say([string]$voice, [string]$text) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice("Microsoft $voice Desktop")
  $ms = New-Object System.IO.MemoryStream
  $s.SetOutputToAudioStream($ms, $fmt)
  $s.Speak($text)
  $s.Dispose()
  return ,$ms.ToArray()
}

function Write-Wav([string]$path, [byte[]]$pcm) {
  $fs = [System.IO.File]::Create($path)
  $w = New-Object System.IO.BinaryWriter($fs)
  $w.Write([Text.Encoding]::ASCII.GetBytes('RIFF')); $w.Write([int](36 + $pcm.Length)); $w.Write([Text.Encoding]::ASCII.GetBytes('WAVEfmt '))
  $w.Write([int]16); $w.Write([int16]1); $w.Write([int16]1); $w.Write([int]16000); $w.Write([int]32000); $w.Write([int16]2); $w.Write([int16]16)
  $w.Write([Text.Encoding]::ASCII.GetBytes('data')); $w.Write([int]$pcm.Length); $w.Write($pcm); $w.Close()
}

function Dialogue([string]$path, $lines) {
  $silence = New-Object byte[] 48000   # 1.5 s between turns
  $all = New-Object System.Collections.Generic.List[byte]
  $all.AddRange([byte[]](New-Object byte[] 16000))
  foreach ($l in $lines) { $all.AddRange([byte[]](Say $l[0] $l[1])); $all.AddRange($silence) }
  $all.AddRange([byte[]](New-Object byte[] 64000))
  Write-Wav $path $all.ToArray()
}

Write-Wav (Join-Path $out 'shopkeeper_enrol.wav') (Say 'Zira' 'Good morning. Welcome to Sharma Kirana Store. We have fresh vegetables, rice, dal and oil today. Tell me what you need and I will pack it for you. Okay. Fifty five. Sixty rupees. It is fine.')
Dialogue (Join-Path $out 'counter_clear.wav') @(@('David', 'I need one kilogram of potatoes for fifty rupees.'), @('Zira', 'It is sixty rupees.'),
                                                @('David', 'Fifty five?'), @('Zira', 'Okay, fifty five.'))
Dialogue (Join-Path $out 'counter_ambiguous.wav') @(@('David', 'Two kilos of rice, please.'), @('Zira', 'Fifty five per kilo.'),
                                                    @('David', 'Can you do a little less?'), @('Zira', 'Let me see.'))
Get-ChildItem $out -Filter *.wav | ForEach-Object { '{0}  {1:N0} bytes' -f $_.Name, $_.Length }
