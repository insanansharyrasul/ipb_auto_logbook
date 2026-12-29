export const repo = 'https://github.com/insanansharyrasul/ipb_auto_logbook';
const latest = `${repo}/releases/latest/download`;

// Set to true once a release includes IPB-Auto-Logbook-Setup.exe. v3.7.0 does not.
const hasWindowsSetup = false;

export const downloads = [
  hasWindowsSetup
    ? { id: 'windows', name: 'Windows', file: 'IPB-Auto-Logbook-Setup.exe', how: 'Jalankan file setup, lalu buka aplikasinya dari menu Start.' }
    : { id: 'windows', name: 'Windows', file: 'IPB-Auto-Logbook-Windows.zip', how: 'Ekstrak ke satu folder, lalu buka IPB-Auto-Logbook.exe.' },
  { id: 'mac', name: 'macOS', file: 'IPB-Auto-Logbook-macOS.zip', how: 'Ekstrak ke satu folder, lalu buka IPB-Auto-Logbook.' },
  { id: 'linux', name: 'Linux', file: 'IPB-Auto-Logbook-Linux.tar.gz', how: 'Ekstrak ke satu folder, lalu jalankan IPB-Auto-Logbook.' },
].map((d) => ({ ...d, url: `${latest}/${d.file}` }));

export const extension = {
  file: 'IPB-Auto-Logbook-Chrome-Extension.zip',
  url: `${latest}/IPB-Auto-Logbook-Chrome-Extension.zip`,
};
