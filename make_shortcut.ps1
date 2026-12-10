# v2.80.1: called by MAKE_SHORTCUT.bat. Makes "Local SessionKeeper" shortcuts on the desktop and in the Start menu with
# the d20 icon and the app's Windows ID (AppUserModelID), so the taskbar treats the running window and the shortcut as
# one app: "Pin to taskbar" then pins the shortcut instead of python.exe. Nothing else on the PC is changed.
param([string]$Root, [string]$Icon)
$ErrorActionPreference = 'Stop'
$AppId = 'LocalSessionKeeper.App'   # the same as APP_ID in app\icon.py

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
public interface IPropertyStoreLsk {
    int GetCount(out uint c);
    int GetAt(uint i, out PropKeyLsk k);
    int GetValue(ref PropKeyLsk k, out PropVarLsk v);
    int SetValue(ref PropKeyLsk k, ref PropVarLsk v);
    int Commit();
}
[StructLayout(LayoutKind.Sequential, Pack = 4)]
public struct PropKeyLsk { public Guid fmtid; public uint pid; }
[StructLayout(LayoutKind.Explicit)]
public struct PropVarLsk { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
public static class LnkIdLsk {
    [DllImport("shell32.dll")]
    static extern int SHGetPropertyStoreFromParsingName([MarshalAs(UnmanagedType.LPWStr)] string path, IntPtr bc,
        int flags, ref Guid iid, [MarshalAs(UnmanagedType.Interface)] out IPropertyStoreLsk store);
    public static void Set(string path, string id) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99");
        IPropertyStoreLsk store;
        Marshal.ThrowExceptionForHR(SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2, ref iid, out store));
        PropKeyLsk key = new PropKeyLsk { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
        PropVarLsk val = new PropVarLsk { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
        try {
            Marshal.ThrowExceptionForHR(store.SetValue(ref key, ref val));
            Marshal.ThrowExceptionForHR(store.Commit());
        } finally {
            Marshal.FreeCoTaskMem(val.p);
            Marshal.ReleaseComObject(store);
        }
    }
}
'@

$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('Programs')) ''))
foreach ($dir in $places) {
    $path = Join-Path $dir 'Local SessionKeeper.lnk'
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = Join-Path $Root '.venv\Scripts\pythonw.exe'
    $s.Arguments = 'app\run_logged.py --log "' + (Join-Path $Root 'logs\LocalSessionKeeper.log') + '" -- "' + (Join-Path $Root '.venv\Scripts\python.exe') + '" -m app.main'
    $s.WorkingDirectory = $Root
    $s.Description = 'Local SessionKeeper'
    if ($Icon -and (Test-Path $Icon)) { $s.IconLocation = "$Icon,0" }
    $s.Save()
    [LnkIdLsk]::Set($path, $AppId)
    Write-Output "Made: $path"
}
