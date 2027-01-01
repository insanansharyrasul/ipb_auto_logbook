export const repo = 'https://github.com/insanansharyrasul/ipb_auto_logbook';
const latest = `${repo}/releases/latest/download`;

const hasWindowsSetup = true;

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

export async function getLatestRelease() {
  try {
    const response = await fetch('https://api.github.com/repos/insanansharyrasul/ipb_auto_logbook/releases/latest', {
      signal: AbortSignal.timeout(2500),
    });
    if (!response.ok) return;
    const { tag_name: tag, assets } = await response.json();
    if (typeof tag !== 'string' || !/^v?\d+\.\d+\.\d+(?:[-.][\w.-]+)?$/.test(tag) || !Array.isArray(assets)) return;
    const installer = assets.find(asset => asset.name === downloads[0].file);
    const checksum = typeof installer?.digest === 'string' && /^sha256:[a-f0-9]{64}$/.test(installer.digest)
      ? installer.digest.slice(7)
      : undefined;
    return {
      tag,
      checksum,
      url: `${repo}/releases/tag/${tag}`,
      windowsUrl: checksum ? `${repo}/releases/download/${tag}/${downloads[0].file}` : downloads[0].url,
    };
  } catch {
    // Keep the page's existing release information if the request fails.
    return;
  }
}
