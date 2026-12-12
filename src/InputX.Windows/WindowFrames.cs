using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.WindowsRuntime;
using InputX.Core;
using Windows.Graphics.Capture;
using Windows.Graphics.DirectX;
using Windows.Graphics.DirectX.Direct3D11;
using Windows.Graphics.Imaging;
using WinRT;

namespace InputX.Windows;

/// A single still per call. The OS capture border stays enabled. There is no desktop or title fallback.
public sealed class WindowFrames(ITargetSession windows,IClock clock) : IFrameSource
{
    private long sequence;
    private int busy;
    public Task<Frame> CaptureAsync(TargetLease selected,CancellationToken token) =>
        Task.Run(()=>ReadAsync(selected,token),token);

    private async Task<Frame> ReadAsync(TargetLease selected,CancellationToken token)
    {
        if (Interlocked.Exchange(ref busy,1)!=0) throw new InvalidOperationException("An observation is already pending.");
        try
        {
            using var timeout=CancellationTokenSource.CreateLinkedTokenSource(token);
            timeout.CancelAfter(TimeSpan.FromSeconds(4));
            if (!windows.Matches(selected) || !GraphicsCaptureSession.IsSupported()) throw new InvalidOperationException();
            var item=ForWindow(selected.Window);
            var size=item.Size;
            if (size.Width<=0 || size.Height<=0 || (long)size.Width*size.Height>24_000_000) throw new InvalidDataException();
            using var device=CreateDevice();
            using var pool=Direct3D11CaptureFramePool.CreateFreeThreaded(device,DirectXPixelFormat.B8G8R8A8UIntNormalized,2,size);
            using var capture=pool.CreateCaptureSession(item);
            capture.IsCursorCaptureEnabled=false;
            var arrived=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            void Available(Direct3D11CaptureFramePool _,object arg) => arrived.TrySetResult();
            void Closed(GraphicsCaptureItem _,object arg) => arrived.TrySetException(new InvalidOperationException());
            item.Closed+=Closed;
            pool.FrameArrived+=Available;
            try
            {
                timeout.Token.ThrowIfCancellationRequested();
                if (!windows.Matches(selected)) throw new InvalidOperationException();
                capture.StartCapture();
                await arrived.Task.WaitAsync(timeout.Token).ConfigureAwait(false);
                using var frame=pool.TryGetNextFrame() ?? throw new InvalidOperationException();
                if (frame.ContentSize.Width!=size.Width || frame.ContentSize.Height!=size.Height) throw new InvalidDataException();
                var age=Stopwatch.GetElapsedTime(0).TotalMilliseconds-frame.SystemRelativeTime.TotalMilliseconds;
                if (age is < -5 or > 250) throw new InvalidDataException("Stale capture.");
                var timestamp=clock.Milliseconds-(long)Math.Ceiling(Math.Max(0,age));
                using var bitmap=await SoftwareBitmap.CreateCopyFromSurfaceAsync(frame.Surface,BitmapAlphaMode.Ignore)
                    .AsTask(timeout.Token).ConfigureAwait(false);
                if (bitmap.PixelWidth!=size.Width || bitmap.PixelHeight!=size.Height || bitmap.BitmapPixelFormat!=BitmapPixelFormat.Bgra8)
                    throw new InvalidDataException();
                var data=new byte[size.Width*size.Height*4];
                bitmap.CopyToBuffer(data.AsBuffer());
                if (timeout.IsCancellationRequested || !windows.Matches(selected) || clock.Milliseconds-timestamp>250 ||
                    !HasPicture(data))
                {
                    Array.Clear(data);
                    throw new InvalidDataException("No usable picture.");
                }
                var origin=FrameOrigin(selected.Window,size.Width,size.Height);
                return new(selected,Interlocked.Increment(ref sequence),timestamp,size.Width,size.Height,data,origin);
            }
            finally { pool.FrameArrived-=Available; item.Closed-=Closed; }
        }
        finally { Volatile.Write(ref busy,0); }
    }

    private static bool HasPicture(byte[] data)
    {
        for (int i=0;i<data.Length;i+=64)
            if (data[i]>8 || data[i+1]>8 || data[i+2]>8) return true;
        return false;
    }

    private static Pixel? FrameOrigin(nint hwnd,int width,int height)
    {
        if (Bounds(hwnd,9,out var box,16)!=0 || box.Right-box.Left!=width || box.Bottom-box.Top!=height) return null;
        return new(box.Left,box.Top);
    }

    private static GraphicsCaptureItem ForWindow(nint hwnd)
    {
        const string name="Windows.Graphics.Capture.GraphicsCaptureItem";
        Guid factoryId=new("3628e81b-3cac-4c60-b7f4-23ce0e0c3356");
        Guid itemId=new("79c3f95b-31f7-4ec2-a464-632ef5d30760");
        nint factory=0,result=0;
        Marshal.ThrowExceptionForHR(WindowsCreateString(name,name.Length,out var str));
        try
        {
            Marshal.ThrowExceptionForHR(RoGetActivationFactory(str,ref factoryId,out factory));
            var method=Marshal.ReadIntPtr(Marshal.ReadIntPtr(factory),3*IntPtr.Size);
            var create=Marshal.GetDelegateForFunctionPointer<CreateForWindow>(method);
            Marshal.ThrowExceptionForHR(create(factory,hwnd,ref itemId,out result));
            return MarshalInterface<GraphicsCaptureItem>.FromAbi(result);
        }
        finally
        {
            if (result!=0) Marshal.Release(result);
            if (factory!=0) Marshal.Release(factory);
            WindowsDeleteString(str);
        }
    }

    private static IDirect3DDevice CreateDevice()
    {
        nint device=0,dxgi=0,wrapper=0;
        Guid iid=new("54ec77fa-1377-44e6-8c32-88fd5f44c84c");
        try
        {
            Marshal.ThrowExceptionForHR(D3D11CreateDevice(0,1,0,32,0,0,7,out device,out _,0));
            Marshal.ThrowExceptionForHR(Marshal.QueryInterface(device,in iid,out dxgi));
            Marshal.ThrowExceptionForHR(CreateDirect3D11DeviceFromDXGIDevice(dxgi,out wrapper));
            return MarshalInterface<IDirect3DDevice>.FromAbi(wrapper);
        }
        finally
        {
            if (wrapper!=0) Marshal.Release(wrapper);
            if (dxgi!=0) Marshal.Release(dxgi);
            if (device!=0) Marshal.Release(device);
        }
    }

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int CreateForWindow(nint self,nint hwnd,ref Guid iid,out nint value);
    [DllImport("combase",ExactSpelling=true,CharSet=CharSet.Unicode)] private static extern int WindowsCreateString(string value,int count,out nint str);
    [DllImport("combase")] private static extern int WindowsDeleteString(nint str);
    [DllImport("combase")] private static extern int RoGetActivationFactory(nint name,ref Guid iid,out nint value);
    [DllImport("d3d11")] private static extern int D3D11CreateDevice(nint adapter,int type,nint module,int flags,nint levels,
        int count,int version,out nint device,out int level,nint context);
    [DllImport("d3d11")] private static extern int CreateDirect3D11DeviceFromDXGIDevice(nint dxgi,out nint result);
    [DllImport("dwmapi",EntryPoint="DwmGetWindowAttribute")] private static extern int Bounds(nint hwnd,int attr,out Native.Rect rect,int size);
}
