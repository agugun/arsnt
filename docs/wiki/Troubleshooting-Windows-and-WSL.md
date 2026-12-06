On Windows, ARSNT runs in Ubuntu under WSL2, set up by `install-arsnt.ps1`. Its refusals, and what to do:

| Message | Meaning | What to do |
| --- | --- | --- |
| WSL is turned off by your organisation's policy | A policy (AllowWSL = 0) blocks WSL | Ask IT to allow WSL2: OPM Flow has no Windows build |
| Virtualisation is turned off in this computer's firmware | WSL2 needs the CPU's virtualisation (Intel VT-x or AMD-V) | Restart into the BIOS/UEFI setup, turn it on, run the script again; on a company laptop, ask IT |
| WSL2 is not installed, and turning it on needs administrator rights | Only that first step needs an administrator | Open PowerShell with Run as administrator and run the script again |
| WSL2 is installed: restart Windows | Windows needs a restart to finish turning WSL on | Restart, then run the script again: it goes on where it stopped |
| Ubuntu-… is Ubuntu 22.04 | ARSNT needs Ubuntu 24.04 or newer | Run the script with -Distro Ubuntu-24.04 (the default), which installs it beside the old one |
| ResInsight for Windows was not installed | Its download failed (offline, or a proxy) | Unzip ResInsight's win64 release into %LOCALAPPDATA%\\Programs\\ResInsight, or run the script again |
| arsnt doctor: ResInsight not found, in WSL | ResInsight for Windows isn't in %LOCALAPPDATA%\\Programs\\ResInsight or C:\\Program Files\\ResInsight | Run the script again, or set \[viewer\] resinsight\_bin to its ResInsight.exe (a C:\\ path is fine) |
| A file under C:\\ isn't found | Windows drives are under /mnt in Ubuntu | Give the path as Explorer copies it (C:\\…) or as /mnt/c/…; a drive WSL doesn't mount (a network share) needs copying into the inbox |
| Files in a linked inbox folder load slowly | Reading across to Windows is slower | Copy large files (SEG-Y, big LAS sets) into the inbox instead of linking them |
