using System.Runtime.InteropServices;

namespace InputX.Windows;

/// The edit window is a safe resting place only. Output always requires the actual target.
internal sealed class CommandFocus(nint target, nint editor)
{
    private const int Idle=0, Editing=1, Executing=2;
    private int state;

    public bool Allows(nint hwnd) => hwnd!=0 && (Volatile.Read(ref state) switch
    {
        Editing=>hwnd==editor,
        Executing=>hwnd==target,
        _=>hwnd==target || hwnd==editor
    });

    public bool Edit(nint foreground) => editor!=0 && foreground==editor &&
        Interlocked.CompareExchange(ref state,Editing,Idle)==Idle;

    // Only deliberate submission, closing the editor or the initial arm handoff calls this.
    public bool Leave(nint foreground) => editor!=0 && foreground==editor &&
        Interlocked.CompareExchange(ref state,Idle,Editing)!=Executing;

    public bool Start(nint foreground) =>
        editor != 0 && foreground == target && Interlocked.CompareExchange(ref state,Executing,Idle)==Idle;

    public void Finish() => Volatile.Write(ref state,Idle);

    public bool ReturnToTarget()
    {
        var current = Native.GetForegroundWindow();
        if (current==target) return Volatile.Read(ref state)==Idle;
        return Leave(current) && SetForegroundWindow(target);
    }

    [DllImport("user32")]
    private static extern bool SetForegroundWindow(nint hwnd);
}
