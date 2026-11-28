@echo off
rem Capture all three menagerie pages (kinds 0-3 / 4-7 / 8-9) in one go.
setlocal
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
for %%I in (0 4 8) do call :one %%I
echo CHARS_DONE >> "%ROOT%\Saved\chars.log"
goto :eof

:one
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -game -windowed -resx=1600 -resy=900 -fsautostart -fsgod -fsmenagerie=%1 -fsmap=0 -fscapture -fsquit=26 -abslog="%ROOT%\Saved\char_%1.log"
if exist "%ROOT%\Saved\Cap_02.png" move /y "%ROOT%\Saved\Cap_02.png" "%ROOT%\Saved\char_%1.png"
echo CHAR_DONE=%1 >> "%ROOT%\Saved\chars.log"
goto :eof
