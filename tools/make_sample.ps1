# Makes a spoken test track with deliberate pauses, using Windows' built-in voice.
param([string]$Out)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.SetOutputToWaveFile($Out)
$s.SpeakSsml('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US"><break time="1500ms"/>Hello everyone, and welcome to my channel.<break time="1800ms"/>Today I want to share the one habit that changed my whole year.<break time="2200ms"/>Um, <break time="300ms"/>every morning, I write down three small goals before I look at my phone.<break time="1600ms"/>It takes two minutes, and it saved me hours every single week.<break time="2500ms"/>Try it tomorrow, and tell me how it goes.<break time="1500ms"/></speak>')
$s.Dispose()
