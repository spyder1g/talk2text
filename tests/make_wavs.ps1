# Generate benchmark clips with Windows text-to-speech: N.wav (16kHz mono) + N.txt
param([string]$Out = "$env:TEMP\t2t_wavs")
New-Item -ItemType Directory -Force $Out | Out-Null
Add-Type -AssemblyName System.Speech
$lines = @(
  "Hey Mike, I wanted to follow up on the quote for the new kitchen cabinets we talked about.",
  "We uploaded forty new photos to the shared folder this morning, mostly from the beach trip.",
  "Can you send me the October invoice and the call log from last week before Friday?",
  "The new menu page is getting about six percent more visits on mobile but almost nothing from desktop.",
  "Let's move the client call to three thirty on Tuesday because the creative isn't ready yet.",
  "Remind me to renew the car insurance, book the dentist, and pick up the dry cleaning.",
  "I think the intro is the real problem, so the video needs a better opener for the first ten seconds.",
  "Honestly the new headphones sound better than I expected, especially for the price."
)
$voices = (New-Object System.Speech.Synthesis.SpeechSynthesizer).GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }
$i = 0
foreach ($l in $lines) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice($voices[$i % $voices.Count])
  $s.Rate = 1
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "Sixteen", "Mono")
  $s.SetOutputToWaveFile("$Out\$i.wav", $fmt)
  $s.Speak($l); $s.Dispose()
  Set-Content -Path "$Out\$i.txt" -Value $l -Encoding UTF8
  $i++
}
"wrote $i clips to $Out"
