@echo off
rem Menagerie screenshot: arg0 = first kind index (0 / 4 / 8).
setlocal
set IDX=%1
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -game -windowed -resx=1600 -resy=900 -fsautostart -fsgod -fsmenagerie=%IDX% -fsmap=0 -fscapture -fsquit=26 -abslog="%ROOT%\Saved\char_%IDX%.log"
if exist "%ROOT%\Saved\Cap_02.png" move /y "%ROOT%\Saved\Cap_02.png" "%ROOT%\Saved\char_%IDX%.png"
echo CHAR_EXIT=%ERRORLEVEL% >> "%ROOT%\Saved\char_%IDX%.log"
endlocal
