using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using InputX.AI;
using InputX.Core;
using Xunit.Abstractions;

namespace InputX.Windows.Tests;

public sealed class VisualApiTests(ITestOutputHelper output)
{
    private sealed class Time : IClock { public long Milliseconds => Environment.TickCount64; }

    public sealed class PersonalAccountFactAttribute : FactAttribute
    {
        public PersonalAccountFactAttribute()
        {
            if (Environment.GetEnvironmentVariable("INPUTX_LUNA_SMOKE")!="1")
                Skip="Optional paid check. Requires consent for one generated landscape and two API calls.";
        }
    }

    // Entirely generated fixture, no window capture, stored profile, file or input executor.
    private static byte[] Landscape()
    {
        const int w=800,h=450;
        var data=new byte[4*w*h];
        var random=new Random(170);
        for (int y=0;y<h;y++)
        for (int x=0;x<w;x++)
        {
            bool Leaf(int cx,int cy,int r)=>(x-cx)*(x-cx)+(y-cy)*(y-cy)<r*r;
            int noise=random.Next(-14,15);
            int rgb=y<218 ? 0x80BFF4 : 0x75B34C;
            if (y>291 && y<308 && x>537 && x<707) rgb=0x448342;
            if (x>=562 && x<596 && y>115 && y<303) rgb=x<574 ? 0x99623C : 0x754530;
            if (Leaf(573,130,71)||Leaf(528,155,47)||Leaf(630,152,49)) rgb=0x286430;
            if (Leaf(577,91,58)||Leaf(530,128,53)||Leaf(628,124,43)) rgb=0x328238;
            if (Leaf(562,85,46)||Leaf(534,109,37)) rgb=0x54A247;
            for (int k=0;k<3;k++) data[4*(y*w+x)+k]=(byte)Math.Clamp(((rgb>>(8*k))&255)+noise,0,255);
        }
        var image=BitmapSource.Create(w,h,96,96,PixelFormats.Bgr32,null,data,w*4);
        using var stream=new MemoryStream();
        var encoder=new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(image));
        encoder.Save(stream);
        return stream.ToArray();
    }

    [Fact]
    public void DetailedGameViewsFitTheSameBoundedPayloadWithoutCropping()
    {
        const int width=1280,height=900;
        byte[] bytes=new byte[width*height*4];
        new Random(93).NextBytes(bytes);
        var image=BitmapSource.Create(width,height,96,96,PixelFormats.Bgr32,null,bytes,4*width);
        byte[] encoded=InputX.App.Still.Png(image);
        var request=new Payload(Analysis.Navigate,[],"look at the pattern","",[..encoded]);
        using var stream=new MemoryStream(request.Png.ToArray());
        var frame=BitmapFrame.Create(stream,BitmapCreateOptions.None,BitmapCacheOption.OnLoad);
        Assert.InRange(frame.PixelWidth,720,width);
        Assert.InRange(Math.Abs((double)width/height-(double)frame.PixelWidth/frame.PixelHeight),0,.004);
    }

    [Fact]
    public void GeneratedSceneIsSuitableForBothRequests()
    {
        var scene=Landscape();
        var sample=new Payload(Analysis.Navigate,[],"Walk to that tree","",[..scene]);
        Assert.InRange(sample.Png.Length,1000,2097152);
        Assert.Empty(sample.Ids);
    }

    [PersonalAccountFact]
    [Trait("Category","LiveApi")]
    public async Task CheckBothVisualEndpointsOnce()
    {
        // Keep the second guard for test runners that cache discovery results.
        Assert.Equal("1",Environment.GetEnvironmentVariable("INPUTX_LUNA_SMOKE"));
        var image=Landscape();
        using var client=new HttpClient(new HttpClientHandler { AllowAutoRedirect=false, UseCookies=false });
        var planner=new LunaPlanner(client,new Time(),LocalCredential.Resolve);
        Assert.True(planner.Available,"Local credential missing.");
        var timer=Stopwatch.StartNew();
        var locate=await planner.PlanAsync(new Payload(Analysis.Navigate,[],"Walk to that tree","",[..image]).Approve(),default);
        output.WriteLine($"Responses {locate.Problem}, {timer.ElapsedMilliseconds} ms, {locate.Plan?.Kind}, {locate.Plan?.Anchor}, confidence {locate.Plan?.Confidence}.");
        timer.Restart();
        var inspect=await planner.PlanAsync(new Payload(Analysis.Decide,[],"tree","",[..image],new(.72,.54)).Approve(),default);
        output.WriteLine($"Decisions {inspect.Problem}, {timer.ElapsedMilliseconds} ms, {inspect.Decision}. Total calls {planner.Calls}.");
        Assert.Equal(2,planner.Calls);
        Assert.Equal(Problem.None,locate.Problem);
        Assert.Equal(Problem.None,inspect.Problem);
        var target=Assert.IsType<VisualPlan>(locate.Plan);
        Assert.Equal("approach",target.Kind);
        Assert.InRange(target.Anchor.U,.60,.85);
        Assert.True(Scene.Permits("Walk to that tree",target));
        var decision=Assert.IsType<VisualDecision>(inspect.Decision);
        Assert.Equal("right",decision.Side);
        Assert.Equal("turn_right",decision.Next);
        Assert.True(decision.Visible>=.8);
    }
}
