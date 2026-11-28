@echo off
rem Damage numbers in real combat: bot fights while -fsdmgnum keeps all four styles alive.
setlocal
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -game -windowed -resx=1600 -resy=900 ^
  -fsauto -fsbot -fsgod -fsdmgnum -fsmap=0 -fscapture -fsquit=22 ^
  -abslog="%ROOT%\Saved\shot_dmg.log"
echo SHOTDMG_EXIT=%ERRORLEVEL% >> "%ROOT%\Saved\shot_dmg.log"
endlocal
