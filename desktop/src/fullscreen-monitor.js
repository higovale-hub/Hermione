const { execFile } = require('child_process');

/**
 * Lightweight Windows fullscreen app/game detector (RF-13 & RNF-01).
 * Uses Win32 GetForegroundWindow + GetWindowRect via PowerShell only while overlay is visible.
 */
const PS_CHECK_FULLSCREEN = `
Add-Type @"
using System;
using System.Runtime.InteropServices;
public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
public class WinFS {
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
  [DllImport("user32.dll")] public static extern int GetSystemMetrics(int nIndex);
}
"@
$h = [WinFS]::GetForegroundWindow()
if ($h -eq [IntPtr]::Zero) { Write-Output "false"; exit }
if ([WinFS]::GetWindowTextLength($h) -eq 0) { Write-Output "false"; exit }
$r = New-Object RECT
[void][WinFS]::GetWindowRect($h, [ref]$r)
$sw = [WinFS]::GetSystemMetrics(0)
$sh = [WinFS]::GetSystemMetrics(1)
if (($r.Right - $r.Left) -ge $sw -and ($r.Bottom - $r.Top) -ge $sh) {
  Write-Output "true"
} else {
  Write-Output "false"
}
`;

function checkWindowsFullscreen() {
  if (process.platform !== 'win32') {
    return Promise.resolve(false);
  }
  return new Promise((resolve) => {
    execFile(
      'powershell.exe',
      ['-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-Command', PS_CHECK_FULLSCREEN],
      { timeout: 2500 },
      (err, stdout) => {
        if (err) return resolve(false);
        resolve(String(stdout || '').trim().toLowerCase() === 'true');
      }
    );
  });
}

module.exports = { checkWindowsFullscreen };
