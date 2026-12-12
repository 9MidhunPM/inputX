using System.Runtime.InteropServices;

namespace InputX.Windows;

/// Registered on the session owner's HWND. The editor and the rail stop on the same notifications.
public sealed class SessionNotifications : IDisposable
{
    private readonly nint window;
    public bool Ready { get; private set; }

    public SessionNotifications(nint window)
    {
        this.window=window;
        Ready=window!=0 && WTSRegisterSessionNotification(window,0);
    }

    public static bool Interrupts(uint message,nint code) => message is
        0x11 or 0x16 or 0x2E0 or 0x7E or 0x2B1 || // logoff, DPI, display or session transition
        message==0x218 && code is 4 or 7 or 18; // suspend or resume

    public void Dispose()
    {
        if (Ready) WTSUnRegisterSessionNotification(window);
        Ready=false;
    }

    [DllImport("wtsapi32")] private static extern bool WTSRegisterSessionNotification(nint hwnd,uint flags);
    [DllImport("wtsapi32")] private static extern bool WTSUnRegisterSessionNotification(nint hwnd);
}
