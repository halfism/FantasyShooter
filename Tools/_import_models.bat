@echo off
rem Import Blender character meshes (ArtSource/Models -> /Game/Art/Models).
setlocal
set EDITOR=G:\Epic\EpicApps\UE_5.8\Engine\Binaries\Win64\UnrealEditor-Cmd.exe
set ROOT=G:\Epic\UnrealProjects\FantasyShooter58
"%EDITOR%" "%ROOT%\FantasyShooter.uproject" -run=pythonscript -script="%ROOT%\Tools\import_models.py" -nullrhi -nosplash -nop4 -stdout -abslog="%ROOT%\Saved\import_models.log"
echo IMPMODELS_EXIT=%ERRORLEVEL% >> "%ROOT%\Saved\import_models.log"
endlocal
