using InputX.Core;

namespace InputX.Core.Tests;

public sealed class NavigationTests : IFrameSource
{
    private readonly ManualClock time=new();
    private readonly Profile map=new(1,"p_board","Pad",2,[new("a_first","forward","Advance","forward",[],new("H","hold",240),"manual",true)]);
    private int frames,decisions;
    private bool live=true;
    private double shift,scale=1;
    private double gain=1.5;
    private int seed=9;
    private string kind="face";
    private bool cutOnMove;
    private readonly List<GameStep> sent=[];
    private Func<VisualDecision>? response;
    private VisualPlan Current => MotionTests.Subject with
    {
        Kind=kind,Anchor=new(.68+shift/520,.49),
        Box=new(.54+shift/520,.22,.82+shift/520,.76)
    };
    public Task<Frame> CaptureAsync(TargetLease target,CancellationToken token)
    {
        Assert.Equal(MotionTests.Window,target);
        Assert.True(live);
        time.Milliseconds+=50;
        return Task.FromResult(MotionTests.Image(++frames,shift,0,scale,seed,time:time.Milliseconds));
    }

    private Answer Plan(Payload p)
    {
        time.Milliseconds+=750;
        if (p.Task==Analysis.Navigate) return new(Plan:Current);
        Assert.Equal(Analysis.Decide,p.Task);
        decisions++;
        var x=Current.Anchor.U;
        return new(Decision:response?.Invoke() ?? new(.99,x>.55?"right":x<.45?"left":"center",.96,.05,.03,
            x>.55?"turn_right":x<.45?"turn_left":"advance",.98));
    }

    private Task<bool> Move(GameStep step,long observed,CancellationToken token)
    {
        Assert.True(live);
        Assert.InRange(time.Milliseconds-observed,0,250);
        sent.Add(step);
        if (step.Motion is { } motion) shift-=motion.X*gain;
        if (cutOnMove) seed++;
        return Task.FromResult(true);
    }
    private Task<string> Run(string input="Face the sign") =>
        new PlayVision(time,MotionTests.Window,map,this,new FixturePlanner(Plan),()=>live,
            (f,ct)=>Task.FromResult(new byte[]{137,80,78,71,13,10,26,10}),Move,(t,f,p)=>Task.CompletedTask)
            .RunAsync(input,true,default);

    [Theory]
    [InlineData(0,1.5)]
    [InlineData(-160,1.0)]
    [InlineData(0,3.0)]
    [InlineData(-93,1.2)]
    public async Task FacesFromEitherSideWithMeasuredSensitivity(double start,double sensitivity)
    {
        shift=start;
        gain=sensitivity;
        var outcome=await Run();
        Assert.Contains("Aligned",outcome);
        Assert.InRange(Current.Anchor.U,.46,.54);
        Assert.InRange(decisions,1,2);
        if (start==-93) Assert.Empty(sent);
        else Assert.InRange(sent.Count,1,12);
        Assert.All(sent,step=>Assert.True(step.Motion is {Valid:true,Y:0}));
    }

    [Theory]
    [InlineData(0,false)]
    [InlineData(-1,false)]
    [InlineData(2,true)]
    public async Task CameraRefusesToRepeatIfNoProgressWrongWayOrSceneCut(double sensitivity,bool cut)
    {
        gain=sensitivity;
        cutOnMove=cut;
        var outcome=await Run();
        Assert.DoesNotContain("Aligned",outcome);
        Assert.Single(sent);
    }

    [Fact]
    public async Task LostSubjectContradictionOrUncertainChoiceStopsBeforeMotion()
    {
        foreach(var bad in new[]{
            new VisualDecision(.4,"right",.93,.05,.03,"turn_right",.9),
            new VisualDecision(.99,"left",.93,.02,.03,"turn_left",.99),
            new VisualDecision(.99,"right",.4,.05,.03,"turn_right",.99),
            new VisualDecision(.99,"right",.99,.05,.03,"stop",.98)})
        {
            response=()=>bad;
            await Run();
            Assert.Empty(sent);
        }
    }

    [Fact]
    public async Task CancellationDuringDecisionsRevokesAllSteps()
    {
        response=()=>{live=false;return new(.99,"right",.98,.1,.02,"turn_right",.99);};
        await Assert.ThrowsAnyAsync<OperationCanceledException>(()=>Run());
        Assert.Empty(sent);
    }
}
