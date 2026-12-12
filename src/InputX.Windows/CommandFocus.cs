using System.Runtime.InteropServices;

namespace InputX.Windows;

/// The edit window is a safe resting place only. Output always requires the actual target.
internal sealed class CommandFocus(nint target, nint editor)
{
    private int executing;

    public bool Allows(nint hwnd) =>
        hwnd != 0 && (hwnd == target || hwnd == editor && Volatile.Read(ref executing) == 0);

    public bool Start(nint foreground) =>
        editor != 0 && foreground == target && Interlocked.CompareExchange(ref executing, 1, 0) == 0;

    public void Finish() => Volatile.Write(ref executing, 0);

    public bool ReturnToTarget()
    {
        var current = Native.GetForegroundWindow();
        if (current == target) return true;
        return editor != 0 && current == editor && Allows(current) && SetForegroundWindow(target);
    }

    [DllImport("user32")]
    private static extern bool SetForegroundWindow(nint hwnd);
}
