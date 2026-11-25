@echo off
rem Music bed offline render + numeric assertions.
rem -fsmusicdump : render the 7 music segments into Saved/FSAudioMusic.wav and
rem                 assert per-segment RMS / peak / clipping. Needs no sound card.
setlocal
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -game -windowed -resx=800 -resy=600 ^
  -fsmusicdump -fsquit=8 -abslog="%ROOT%\Saved\music.log"
echo MUSIC_BAT_EXIT=%ERRORLEVEL% >> "%ROOT%\Saved\music.log"
endlocal
