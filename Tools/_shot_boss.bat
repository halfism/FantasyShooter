@echo off
rem Boss art review: spawn kind 5 (archmage), 8 (warlord), 9 (tyrant) and photograph each.
setlocal
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
for %%I in (5 8 9) do call :one %%I
echo BOSS_DONE >> "%ROOT%\Saved\boss.log"
goto :eof

:one
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -game -windowed -resx=1600 -resy=900 -fsautostart -fsgod -fsboss=%1 -fscam=1980,-55 -fsmap=0 -fscapture -fsquit=26 -abslog="%ROOT%\Saved\boss_%1.log"
if exist "%ROOT%\Saved\Cap_01.png" move /y "%ROOT%\Saved\Cap_01.png" "%ROOT%\Saved\boss_%1.png"
echo BOSS_ONE=%1 >> "%ROOT%\Saved\boss.log"
goto :eof
