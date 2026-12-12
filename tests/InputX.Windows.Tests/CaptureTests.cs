using System.Diagnostics;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using InputX.Core;
using Xunit.Abstractions;

namespace InputX.Windows.Tests;

public sealed class CaptureTests(ITestOutputHelper output)
{
    public sealed class CaptureFactAttribute : FactAttribute
    {
        public CaptureFactAttribute()
        {
            if (Environment.GetEnvironmentVariable("INPUTX_TEST_SURFACE")!="1")
                Skip="Opt in to a temporary, nonactivating generated test surface.";
        }
    }

    // No window enumeration or desktop capture. This source can only match the test's own WPF surface.
    private sealed class Surface(TargetLease target) : ITargetSession, IClock
    {
        public long Milliseconds => Environment.TickCount64;
        public bool Matches(TargetLease lease) => lease==target &&
            Native.GetWindowThreadProcessId(target.Window,out int pid)!=0 && pid==Environment.ProcessId;
        public bool Foreground(TargetLease lease) => false;
        public IReadOnlyList<WindowChoice> List()=>[];
    }

    [CaptureFact]
    [Trait("Category","Device")]
    public async Task ObserveOnlyGeneratedClientThroughASeparateOccludingWindow()
    {
        Assert.Equal("1",Environment.GetEnvironmentVariable("INPUTX_TEST_SURFACE"));
        var done=new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        string stage="Starting test thread";
        var thread=new Thread(()=>
        {
            stage="Creating windows";
            var front=new Window {WindowStyle=WindowStyle.None,Background=Brushes.White,Left=100,Top=110,
                Width=150,Height=90,ShowActivated=false,ShowInTaskbar=false};
            var test=new Window {Title="InputX capture check",Left=40,Top=40,Width=480,Height=280,
                ShowActivated=false,ShowInTaskbar=false,Background=Brushes.Red};
            test.Loaded+=async (_,_) =>
            {
                try
                {
                    stage="Reading the test client";
                    var hwnd=new WindowInteropHelper(test).Handle;
                    Assert.True(Native.GetClientRect(hwnd,out var r));
                    Native.Point top=default;
                    Assert.True(Native.ClientToScreen(hwnd,ref top));
                    var target=new TargetLease(Guid.NewGuid(),hwnd,Environment.ProcessId,0,
                        new(top.X,top.Y,r.Right,r.Bottom),Native.GetDpiForWindow(hwnd),1);
                    var own=new Surface(target);
                    var source=new WindowFrames(own,own);
                    front.Show();
                    stage="Waiting for rendering";
                    List<long> times=[];
                    long previous=0;
                    foreach(var shade in new[]{Brushes.Red,Brushes.Blue,Brushes.Lime,Brushes.Red})
                    {
                        test.Background=shade;
                        await Task.Delay(100);
                        var watch=Stopwatch.StartNew();
                        stage=$"Acquiring frame {previous+1}";
                        using var frame=await source.CaptureAsync(target,default);
                        stage="Cropping to client";
                        using var client=Scene.Client(frame);
                        times.Add(watch.ElapsedMilliseconds);
                        Assert.Equal(r.Right,client.Width);
                        Assert.Equal(r.Bottom,client.Height);
                        Assert.True(client.Fresh(target,own.Milliseconds));
                        Assert.True(client.Id>previous);
                        previous=client.Id;
                        // A title, the white overlay or the previous frame would violate this.
                        for (int y=4;y<client.Height-4;y+=12)
                        for (int x=4;x<client.Width-4;x+=12)
                        {
                            int p=4*(y*client.Width+x);
                            Assert.Equal(shade.Color.R,client.Pixels[p+2]);
                            Assert.Equal(shade.Color.G,client.Pixels[p+1]);
                            Assert.Equal(shade.Color.B,client.Pixels[p]);
                        }
                    }
                    done.TrySetResult($"DPI {target.Dpi}, {r.Right}x{r.Bottom} client. Capture and crop ms {string.Join(", ",times)}");
                }
                catch (Exception error) { done.TrySetException(error); }
                finally { front.Close(); test.Close(); Dispatcher.CurrentDispatcher.InvokeShutdown(); }
            };
            try { stage="Loading the surface"; test.Show(); Dispatcher.Run(); }
            catch (Exception error) { done.TrySetException(error); }
        }) { IsBackground=true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        try { output.WriteLine(await done.Task.WaitAsync(TimeSpan.FromSeconds(15))); }
        catch (TimeoutException e) { throw new TimeoutException(stage,e); }
        Assert.True(thread.Join(TimeSpan.FromSeconds(3)));
    }
}
