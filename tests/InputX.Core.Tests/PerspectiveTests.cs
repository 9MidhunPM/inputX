using InputX.Core;

namespace InputX.Core.Tests;

/// A pinhole camera, stationary reticle, textured upright panel and a ground plane with different parallax.
/// The recording port updates the camera in response to the real controller's individual commands.
public sealed class PerspectiveTests : IFrameSource
{
    private const int W=1088,H=612;
    private const double Lens=455;
    private readonly TargetLease window=new(Guid.NewGuid(),1,2,3,new(0,0,W,H),96,1);
    private readonly ManualClock clock=new();
    private double bearing,range=7.7,sensitivity;
    private bool layered;
    private int sequence,moves,turns,checks;
    private readonly List<string> history=[];

    private double Center=>.5+Lens*Math.Tan(bearing)/W;
    private VisualPlan Target
    {
        get
        {
            double f=Lens/(range*Math.Cos(bearing));
            double span=layered?1.42:1;
            return new("approach","patterned panel","one visible surface",.97,
                new(Center-span*f/W,.5-(layered?2.15:1.4)*f/H,Center+span*f/W,.5+1.4*f/H),new(Center,.5),"","none");
        }
    }

    public Task<Frame> CaptureAsync(TargetLease lease,CancellationToken token)
    {
        double cos=Math.Cos(bearing),sin=Math.Sin(bearing);
        byte[] pixels=new byte[W*H*4];
        static int Texture(int x,int y)
        {
            uint n=(uint)(x*937247+y*8355961);
            n=(n^(n>>16))*0x7feb352d;
            return (int)((n^(n>>16))%140);
        }
        for(int y=0;y<H;y++)
        for(int x=0;x<W;x++)
        {
            double u=(x-W*.5)/Lens,v=(y-H*.5+(layered?Math.Sin(moves*2.3)*6:0))/Lens;
            double depth=range/(cos+u*sin);
            double a=(u*cos-sin)*depth,b=v*depth;
            int luma=211;
            if (v>0) luma=46+Texture((int)Math.Floor(u*10/v),(int)Math.Floor(10/v))/3;
            if (!layered && Math.Abs(a)<1 && Math.Abs(b)<1.4)
                luma=32+Texture((int)Math.Floor(a*15),(int)Math.Floor(b*15));
            if (layered)
            {
                // A narrow support under a wider overhang at a different depth.
                // The box includes sky, foreground floor and a body with two distinct scales.
                if (Math.Abs(a)<.39 && Math.Abs(b)<1.4)
                    luma=39+Texture((int)Math.Floor(a*17),(int)Math.Floor(b*9))/2;
                double near=1-.55/range;
                double x2=a*near,y2=b*near;
                if (Math.Abs(x2)<1.31 && y2 is >-2.0 and <-.42)
                    luma=21+Texture((int)Math.Floor(x2*13),(int)Math.Floor(y2*13));
                luma+=moves%3*3;
            }
            if (x==W/2 && Math.Abs(y-H/2)<9 || y==H/2 && Math.Abs(x-W/2)<9) luma=255;
            int i=4*(y*W+x);
            pixels[i]=pixels[i+1]=pixels[i+2]=(byte)luma;
        }
        clock.Milliseconds+=45;
        return Task.FromResult(new Frame(lease,++sequence,clock.Milliseconds,W,H,pixels));
    }

    private Answer Assess(Payload p)
    {
        clock.Milliseconds+=300;
        if (p.Task==Analysis.Navigate) return new(Plan:Target);
        checks++;
        string side=Center switch {<.45=>"left",>.55=>"right",_=>"center"};
        bool near=range<=3.35;
        return new(Decision:new(.99,side,.98,near?.95:.06,.03,
            near?"stop":side=="center"?"advance":"turn_"+side,.97));
    }

    private Task<bool> Record(GameStep step,long stamp,CancellationToken token)
    {
        if (step.Motion is { } turn)
        {
            turns++;
            bearing-=sensitivity*turn.X;
        }
        else
        {
            Assert.Equal("a_first",step.ActionId);
            Assert.InRange(Center,.44,.56);
            moves++;
            double dz=step.PulseMs*.00345;
            double x=Math.Sin(bearing)*range,z=Math.Cos(bearing)*range-dz;
            bearing=Math.Atan2(x,z);
            range=Math.Sqrt(x*x+z*z);
        }
        return Task.FromResult(true);
    }

    [Theory]
    [InlineData(0,.0022)]
    [InlineData(-.42,.00195)]
    [InlineData(.44,.0028)]
    public Task ASubjectWithMultipleDepthsAndHeadMotionStaysInView(double start,double gain)
    {
        layered=true;
        return Run(start,gain);
    }

    [Theory]
    [InlineData(0,.002)]
    [InlineData(-.34,.0016)]
    [InlineData(.45,.0032)]
    [InlineData(.058,.002)]
    [InlineData(-.66,.0024)]
    [InlineData(.62,.0011)]
    public Task ReacquiresAProjectedSubjectAcrossParallaxAndPerspective(double start,double gain)=>Run(start,gain);

    private async Task Run(double start,double gain)
    {
        bearing=start;
        sensitivity=gain;
        var map=new Profile(1,"p_demo","Demo",1,[new("a_first","forward","Advance","forward",[],new("H","hold",240),"manual",true)]);
        var game=new PlayVision(clock,window,map,this,new FixturePlanner(Assess),()=>true,
            (f,ct)=>Task.FromResult(new byte[]{137,80,78,71,13,10,26,10}),Record,(message,f,p)=>
            {
                history.Add($"{message} u={Center:F3} estimate={p?.Anchor.U:F3} r={range:F2}");
                return Task.CompletedTask;
            });
        string result=await game.RunAsync("Walk towards the patterned panel",true,default);
        Assert.True(result.Contains("near"),result+Environment.NewLine+string.Join(Environment.NewLine,history));
        Assert.InRange(checks,2,4);
        Assert.InRange(turns,start==0?0:1,14);
        Assert.InRange(moves,5,9);
        Assert.InRange(range,1.65,3.35);
        Assert.InRange(Center,.46,.54);
    }
}
