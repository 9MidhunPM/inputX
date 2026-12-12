using System.Runtime.InteropServices;
using InputX.Core;

namespace InputX.Windows;

/// The listener owns its thread, registrations and WinEvent delegates. It never waits for WPF.
internal sealed class SafetyLoop : IDisposable
{
    private readonly TargetLease lease;
    private readonly Action<string,bool> revoke;
    private readonly Action select;
    private readonly int stopKey, switchKey, commandKey;
    private readonly CommandFocus focus;
    private readonly Action toggle;
    private readonly Thread thread;
    private readonly ManualResetEventSlim started = new(false);
    private uint threadId;
    private volatile bool closing;
    private volatile bool ready;
    public bool Ready => ready && thread.IsAlive && !closing;

    internal static bool ValidShortcuts(int stop, int scan, int bar) =>
        stop is >= 6 and <= 11 && (scan == 0 || scan is >= 6 and <= 11 && scan != stop) &&
        (bar == 0 || bar is >= 6 and <= 11 && bar != stop && bar != scan);

    public SafetyLoop(TargetLease target, int stop, int scan, Action<string,bool> revoke, Action select,
        CommandFocus focus, int commandKey, Action toggle)
    {
        lease = target;
        this.revoke = revoke;
        this.select = select;
        this.focus = focus;
        this.commandKey = commandKey;
        this.toggle = toggle;
        stopKey = stop;
        switchKey = scan;
        thread = new(Run) { IsBackground = true, Name = "InputX Stop" };
        thread.Start();
        started.Wait(TimeSpan.FromSeconds(2));
    }

    private void Changed(nint hook, uint type, nint hwnd, int obj, int child, uint thread, uint time)
    {
        if (closing) return;
        if (type == 3 && !focus.Allows(hwnd)) revoke("Focus changed. Check your window.", false);
        if (type == 0x8001 && obj == 0 && child == 0 && hwnd == lease.Window)
            revoke("Window closed. Choose it again.", true);
    }

    private void Run()
    {
        threadId = GetCurrentThreadId();
        EventProc callback = Changed;
        nint foreground = 0, destroy = 0;
        bool stop = false, scan = false, bar = false;
        try
        {
            _ = PeekMessage(out _,0,0,0,0);
            stop = ValidShortcuts(stopKey,switchKey,commandKey) && RegisterHotKey(0,1,0x4006,(uint)(0x6F + stopKey));
            bar = commandKey == 0 || stop && RegisterHotKey(0,3,0x4006,(uint)(0x6F + commandKey));
            scan = switchKey == 0 || switchKey is >= 6 and <= 11 && switchKey != stopKey &&
                RegisterHotKey(0,2,0x4000,(uint)(0x6F + switchKey));
            foreground = SetWinEventHook(3,3,0,callback,0,0,0);
            destroy = SetWinEventHook(0x8001,0x8001,0,callback,(uint)lease.ProcessId,0,0);
            ready = stop && scan && bar && foreground != 0 && destroy != 0;
            started.Set();
            while (ready && !closing && GetMessage(out var message,0,0,0) > 0)
            {
                if (message.Id == 0x312 && message.W == 1) revoke("Shortcut Stop. Input is off.",false);
                else if (message.Id == 0x312 && message.W == 2) select();
                else if (message.Id == 0x312 && message.W == 3) toggle();
                else DispatchMessage(ref message);
            }
        }
        finally
        {
            ready = false;
            if (!closing) revoke("Stop or switch shortcut unavailable. Return to setup.",true);
            if (foreground != 0) UnhookWinEvent(foreground);
            if (destroy != 0) UnhookWinEvent(destroy);
            if (stop) UnregisterHotKey(0,1);
            if (scan && switchKey != 0) UnregisterHotKey(0,2);
            if (bar && commandKey != 0) UnregisterHotKey(0,3);
            GC.KeepAlive(callback);
            started.Set();
        }
    }

    public void Dispose()
    {
        closing = true;
        PostThreadMessage(threadId,0x12,0,0);
        if (thread.Join(1500)) started.Dispose();
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Message { public nint Window; public uint Id; public nint W,L; public uint Time; public Native.Point Point; public uint Private; }
    private delegate void EventProc(nint hook,uint type,nint hwnd,int obj,int child,uint thread,uint time);
    [DllImport("kernel32")] private static extern uint GetCurrentThreadId();
    [DllImport("user32")] private static extern bool RegisterHotKey(nint hwnd,int id,uint modifiers,uint key);
    [DllImport("user32")] private static extern bool UnregisterHotKey(nint hwnd,int id);
    [DllImport("user32",EntryPoint="PeekMessageW")] private static extern bool PeekMessage(out Message msg,nint hwnd,uint first,uint last,uint remove);
    [DllImport("user32",EntryPoint="GetMessageW")] private static extern int GetMessage(out Message msg,nint hwnd,uint first,uint last);
    [DllImport("user32",EntryPoint="DispatchMessageW")] private static extern nint DispatchMessage(ref Message msg);
    [DllImport("user32",EntryPoint="PostThreadMessageW")] private static extern bool PostThreadMessage(uint thread,uint msg,nint w,nint l);
    [DllImport("user32")] private static extern nint SetWinEventHook(uint min,uint max,nint mod,EventProc callback,uint pid,uint thread,uint flags);
    [DllImport("user32")] private static extern bool UnhookWinEvent(nint hook);
}
