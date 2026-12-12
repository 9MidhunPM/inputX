using InputX.Core;
using System.Runtime.InteropServices;

namespace InputX.Windows;

internal sealed class Win32Output(ITargetSession targets, Func<bool> stopReady) : IOutputPort
{
    [DllImport("user32",SetLastError=true)] private static extern uint SendInput(uint n, NativeInput[] inputs, int size);
    [DllImport("user32")] private static extern short GetAsyncKeyState(int vk);
    [DllImport("user32",EntryPoint="MapVirtualKeyExW")] private static extern uint MapVirtualKeyEx(uint code, uint type, nint layout);
    [DllImport("user32")] internal static extern bool GetCursorPos(out Native.Point point);
    [DllImport("user32")] internal static extern nint WindowFromPoint(Native.Point point);
    private static bool Down(int key) => GetAsyncKeyState(key) < 0;
    private static bool ModifierHeld => Down(16) || Down(17) || Down(18) || Down(91) || Down(92);
    public bool Eligible(TargetLease target) => stopReady() && targets.Foreground(target);
    public bool CanMove(TargetLease target) => !ModifierHeld && !Down(1) && !Down(2) && !Down(4) &&
        GetCursorPos(out var position) && Inside(target,position);

    internal static int Virtual(string code) => code switch
    {
        "MouseLeft" => 1, "MouseRight" => 2, "Space" => 32, "Left" => 37, "Up" => 38, "Right" => 39, "Down" => 40,
        {Length:1} when char.IsAsciiLetterUpper(code[0]) || char.IsAsciiDigit(code[0]) => code[0],
        _ => 0
    };

    internal static bool Inside(TargetLease lease, Native.Point pt) =>
        lease.Client.Contains(pt.X,pt.Y) && Native.GetAncestor(WindowFromPoint(pt),2) == lease.Window;

    public bool Resolve(TargetLease target, Binding binding, out Stroke stroke)
    {
        stroke = default;
        int vk = Virtual(binding.Code);
        if (vk == 0 || Down(vk) || ModifierHeld) return false;
        if (binding.Mouse)
        {
            if (!GetCursorPos(out var cursor) || !Inside(target,cursor) || Down(1) || Down(2)) return false;
            stroke = new(0,false,vk == 1 ? 2 : 8,false);
            return true;
        }
        uint code = MapVirtualKeyEx((uint)vk, 4, target.Layout);
        if ((code & 255) == 0 || (code >> 8) is not (0 or 0xE0)) return false;
        stroke = new((ushort)(code & 255),(code >> 8) == 0xE0,0,false);
        return true;
    }

    public int Write(params Stroke[] events) =>
        (int)SendInput((uint)events.Length,Array.ConvertAll(events,e => e.Native()), Marshal.SizeOf<NativeInput>());
}
