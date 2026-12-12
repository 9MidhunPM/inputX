using InputX.Core;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace InputX.Windows;

public sealed record WindowChoice(string Caption, TargetLease Lease)
{
    public override string ToString() => $"{Caption}   ·   {Lease.ProcessId} / {Lease.Window:X}";
}

public interface ITargetSession
{
    IReadOnlyList<WindowChoice> List();
    bool Matches(TargetLease lease);
    bool Foreground(TargetLease lease);
}

public sealed class Targets : ITargetSession
{
    public IReadOnlyList<WindowChoice> List()
    {
        List<WindowChoice> result = [];
        Native.EnumWindows((hwnd,_) =>
        {
            var title = new StringBuilder(220);
            if (Native.GetWindowText(hwnd,title,title.Capacity) > 0 && Inspect(hwnd,Guid.NewGuid()) is { } lease)
                result.Add(new(title.ToString(),lease));
            return true;
        }, 0);
        return result;
    }

    public bool Matches(TargetLease lease) => Inspect(lease.Window,lease.Id) == lease;
    public bool Foreground(TargetLease lease) => Matches(lease) && Native.GetForegroundWindow() == lease.Window;

    internal static bool Standard(nint process)
    {
        if (!Native.OpenProcessToken(process, 8, out var token)) return false;
        using (token)
            return Native.GetTokenInformation(token,20,out var elevated,4,out _) && elevated == 0;
    }

    private static TargetLease? Inspect(nint hwnd, Guid id)
    {
        if (hwnd == 0 || hwnd == Native.GetShellWindow() || !Native.IsWindowVisible(hwnd) ||
            Native.IsIconic(hwnd) || !Native.IsWindowEnabled(hwnd) || Native.GetAncestor(hwnd,2) != hwnd ||
            (Native.GetWindowLongPtr(hwnd,-20) & (0x80 | 0x08000000)) != 0 ||
            Native.DwmGetWindowAttribute(hwnd,14,out var cloaked,4) != 0 || cloaked != 0) return null;
        uint thread = Native.GetWindowThreadProcessId(hwnd, out int pid);
        if (thread == 0 || pid == Environment.ProcessId || pid <= 4 || !Standard(Native.GetCurrentProcess())) return null;
        using var process = Native.OpenProcess(0x1000,false,pid);
        if (process.IsInvalid || !Standard(process.DangerousGetHandle()) ||
            !Native.GetProcessTimes(process,out long started, out _, out _, out _) ||
            !Native.GetClientRect(hwnd,out Native.Rect rect) || rect.Right <= 0 || rect.Bottom <= 0) return null;
        Native.Point origin = default;
        var dpi = Native.GetDpiForWindow(hwnd);
        var layout = Native.GetKeyboardLayout(thread);
        if (!Native.ClientToScreen(hwnd,ref origin) || dpi == 0 || layout == 0 ||
            Native.GetWindowThreadProcessId(hwnd,out var current) != thread || current != pid) return null;
        return new(id,hwnd,pid,started,new(origin.X,origin.Y,rect.Right,rect.Bottom),dpi,layout);
    }
}

internal static partial class Native
{
    [StructLayout(LayoutKind.Sequential)]
    internal struct Point { public int X,Y; }
    [StructLayout(LayoutKind.Sequential)]
    internal struct Rect { public int Left,Top,Right,Bottom; }
    internal delegate bool Enumerate(nint hwnd, nint state);
    [DllImport("user32")] internal static extern bool EnumWindows(Enumerate callback, nint state);
    [DllImport("user32",CharSet=CharSet.Unicode)] internal static extern int GetWindowText(nint hwnd, StringBuilder title, int size);
    [DllImport("user32")] internal static extern nint GetShellWindow();
    [DllImport("user32")] internal static extern nint GetAncestor(nint hwnd, int flag);
    [DllImport("user32")] internal static extern bool IsWindowVisible(nint hwnd);
    [DllImport("user32")] internal static extern bool IsWindowEnabled(nint hwnd);
    [DllImport("user32")] internal static extern bool IsIconic(nint hwnd);
    [DllImport("user32", EntryPoint="GetWindowLongPtrW")] internal static extern nint GetWindowLongPtr(nint hwnd, int index);
    [DllImport("dwmapi")] internal static extern int DwmGetWindowAttribute(nint hwnd,int attr, out int value, int size);
    [DllImport("user32")] internal static extern uint GetWindowThreadProcessId(nint hwnd,out int pid);
    [DllImport("kernel32")] internal static extern SafeProcessHandle OpenProcess(int access,bool inherit,int id);
    [DllImport("kernel32")] internal static extern nint GetCurrentProcess();
    [DllImport("advapi32")] internal static extern bool OpenProcessToken(nint process,int access,out SafeAccessTokenHandle token);
    [DllImport("advapi32")] internal static extern bool GetTokenInformation(SafeAccessTokenHandle token,int info,out int value,int size,out int written);
    [DllImport("kernel32")] internal static extern bool GetProcessTimes(SafeProcessHandle process,out long start,out long end,out long kernel,out long user);
    [DllImport("user32")] internal static extern bool GetClientRect(nint hwnd,out Rect rect);
    [DllImport("user32")] internal static extern bool ClientToScreen(nint hwnd,ref Point point);
    [DllImport("user32")] internal static extern nint GetKeyboardLayout(uint thread);
    [DllImport("user32")] internal static extern uint GetDpiForWindow(nint hwnd);
    [DllImport("user32")] internal static extern nint GetForegroundWindow();
}
