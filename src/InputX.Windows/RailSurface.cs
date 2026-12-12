using InputX.Core;
using System.Runtime.InteropServices;

namespace InputX.Windows;

public sealed record SurfaceHit(string Id, bool Hold, bool Stop);

/// Subclass before WPF translates pointer messages. All screen coordinates are physical.
public sealed class RailSurface : IDisposable
{
    private readonly nint window;
    private readonly Subclass procedure;
    private readonly Gesture gesture = new();
    private readonly Func<int,int,SurfaceHit?> hitTest;
    private readonly Action<Phase,string?> action;
    private readonly Action<string> halt;
    private bool registered, subclassed;
    public bool Active => gesture.Active;
    public bool Ready => registered && subclassed;

    public RailSurface(nint window, Func<int,int,SurfaceHit?> hitTest, Action<Phase,string?> action, Action<string> halt)
    {
        this.window = window;
        this.hitTest = hitTest;
        this.action = action;
        this.halt = halt;
        procedure = Handle;
        var style = Native.GetWindowLongPtr(window,-20);
        SetWindowLongPtr(window,-20,style | 0x08000080);
        if ((Native.GetWindowLongPtr(window,-20) & 0x08000000) == 0) return;
        subclassed = SetWindowSubclass(window,procedure,1,0);
        registered = WTSRegisterSessionNotification(window,0);
        if (IsTouchWindow(window,out _)) UnregisterTouchWindow(window);
    }

    public void Reset()
    {
        if (gesture.Cancel() == Phase.Lift) action(Phase.Lift,null);
    }

    private nint Handle(nint hwnd,uint msg,nint w,nint l,nuint id,nuint data)
    {
        try
        {
            switch (msg)
            {
                case 0x21: return 3; // MA_NOACTIVATE
                case 0x24B: return 3; // PA_NOACTIVATE
                case 0x246 or 0x245 or 0x247:
                    if ((w & 0x80000000L) != 0) { Reset(); return 0; }
                    Process(msg,(int)(w & 0xFFFF),new(){ X=(short)l, Y=(short)(l >> 16) });
                    return 0;
                case 0x249 or 0x24C or 0x215 or 0x1F:
                    Reset();
                    break;
                case 0x201 or 0x202 or 0x200 or 0x203:
                    if (Gesture.Promoted(GetMessageExtraInfo())) return 0;
                    var point = new Native.Point { X=(short)l, Y=(short)(l >> 16) };
                    if (!Native.ClientToScreen(hwnd,ref point)) { Reset(); return 0; }
                    if (msg is 0x201 or 0x203) SetCapture(hwnd);
                    Process(msg,-1,point);
                    if (msg == 0x202 && GetCapture() == hwnd) ReleaseCapture();
                    return 0;
                case 0x2A3: // WM_MOUSELEAVE
                    if (GetCapture() != hwnd && !gesture.Active) Reset();
                    break;

            }
            if (msg is 0x2E0 or 0x7E or 0x2B1 || msg == 0x218 && w is 4 or 7 or 18)
            {
                Reset();
                halt("Display or session changed. Check the window.");
            }
        }
        catch
        {
            halt("Contact was interrupted. Return to setup.");
            return 0;
        }
        return DefSubclassProc(hwnd,msg,w,l);
    }

    private void Process(uint msg,int id,Native.Point p)
    {
        var hit = hitTest(p.X,p.Y);
        var result = msg switch
        {
            0x201 or 0x203 or 0x246 => gesture.Down(id,hit?.Id,hit?.Hold == true,hit?.Stop == true),
            0x202 or 0x247 => gesture.Up(id,hit?.Id),
            _ => gesture.Move(id,hit?.Id)
        };
        if (result != Phase.None) action(result,hit?.Id);
    }

    public void Dispose()
    {
        Reset();
        if (registered) WTSUnRegisterSessionNotification(window);
        if (subclassed) RemoveWindowSubclass(window,procedure,1);
        registered = subclassed = false;
    }

    private delegate nint Subclass(nint hwnd,uint msg,nint w,nint l,nuint id,nuint data);
    [DllImport("user32",EntryPoint="SetWindowLongPtrW")] private static extern nint SetWindowLongPtr(nint hwnd,int index,nint value);
    [DllImport("comctl32")] private static extern bool SetWindowSubclass(nint hwnd,Subclass proc,nuint id,nuint data);
    [DllImport("comctl32")] private static extern bool RemoveWindowSubclass(nint hwnd,Subclass proc,nuint id);
    [DllImport("comctl32")] private static extern nint DefSubclassProc(nint hwnd,uint msg,nint w,nint l);
    [DllImport("user32")] private static extern nint GetMessageExtraInfo();
    [DllImport("user32")] private static extern nint SetCapture(nint hwnd);
    [DllImport("user32")] private static extern nint GetCapture();
    [DllImport("user32")] private static extern bool ReleaseCapture();
    [DllImport("user32")] private static extern bool IsTouchWindow(nint hwnd,out uint flags);
    [DllImport("user32")] private static extern bool UnregisterTouchWindow(nint hwnd);
    [DllImport("wtsapi32")] private static extern bool WTSRegisterSessionNotification(nint hwnd,uint flags);
    [DllImport("wtsapi32")] private static extern bool WTSUnRegisterSessionNotification(nint hwnd);
}
