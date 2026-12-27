Optional SDK binaries and compiled helpers are local-only; obtain them under their own licenses.

Moving portraits need **Live2D Cubism Core**, once per model and outfit, to work out the movement that is then kept in
the editor's cache. It is never sent to the page and is not part of this repository. It is looked for, in this order
(`native_core.library`):

1. the file named by the environment variable `STUDIO_CUBISM_CORE`;
2. on Windows, the game's own copy: `StudentAge_Data/Plugins/x86_64/Live2DCubismCore.dll`;
3. this folder: `libLive2DCubismCore.dylib` (Mac) or `Live2DCubismCore.dll` (Windows);
4. the folder `native` in the editor's user data folder, which survives updates;
5. the folder `standalone/native` of the installed app, for code that arrived as an online update.

`desktop/package.py` puts the library named by `STUDIO_CUBISM_CORE` into the Mac app; published builds do not contain it.

`PortraitMetal`, a helper that draws the still pictures quickly on a Mac (`desktop/PortraitMetal.swift`), may lie in any of
the folders above. Without it the portable renderer draws the same pictures, only slower. Without Cubism Core the original illustrations are shown.
