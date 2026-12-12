using InputX.Core;

namespace InputX.Core.Tests;

public sealed class NavigationTests : IFrameSource
{
    private readonly ManualClock time=new();
    private Profile map=new(1,"p_board","Pad",2,[new("a_first","forward","Advance","forward",[],new("H","hold",240),"manual",true)]);
    private int frames,decisions;
    private bool live=true;
    private double shift,scale=1;
    private double gain=1.5;
    private int seed=9;
    private int walked;
    private bool stuck;
    private bool drift;
    private double driftPixels=38;
    private bool blocked;
    private string kind="face";
    private string after="none";
    private double ready=.98,vertical;
    private bool blockedAtEnd;
    private int finishes;
    private int lastFinishFrame;
    private bool cutOnMove;
    private bool loseOnCorrection;
    private readonly List<GameStep> sent=[];
    private Func<VisualDecision>? response;
    private VisualPlan Current => MotionTests.Subject with
    {
        Kind=kind,After=after,Anchor=new(.68+shift/520,.49+vertical/300),
        Box=new(.54+shift/520,.22+vertical/300,.82+shift/520,.76+vertical/300)
    };
    public Task<Frame> CaptureAsync(TargetLease target,CancellationToken token)
    {
        Assert.Equal(MotionTests.Window,target);
        Assert.True(live);
        time.Milliseconds+=50;
        return Task.FromResult(MotionTests.Image(++frames,shift,vertical,scale,seed,time:time.Milliseconds));
    }

    private Answer Plan(Payload p)
    {
        time.Milliseconds+=750;
        if (p.Task==Analysis.Navigate) return new(Plan:Current);
        Assert.Equal(Analysis.Decide,p.Task);
        Assert.Equal(after,p.After);
        Assert.Equal(kind=="face",p.Facing);
        decisions++;
        var x=Current.Anchor.U;
        bool close=scale>=1.43;
        string centered=p.Facing ? Current.Anchor.V switch {<.44=>"look_up",>.56=>"look_down",_=>"centered"} : "advance";
        return new(Decision:response?.Invoke() ?? new(.99,x>.55?"right":x<.45?"left":"center",.96,close?.94:.05,
            blocked || close && blockedAtEnd?.96:.03,
            close || blocked?"stop":x>.55?"turn_right":x<.45?"turn_left":centered,.98,close ? ready : 0));
    }

    private Task<bool> Move(GameStep step,long observed,CancellationToken token)
    {
        Assert.True(live);
        Assert.InRange(time.Milliseconds-observed,0,250);
        sent.Add(step);
        if (step.ActionId=="a_action" || after=="look_up" && step.Motion?.Y<0 || step.ActionId=="a_first" && scale>=1.43)
        {
            Assert.True(walked>=4);
            Assert.True(ready>=.9);
            finishes++;
            lastFinishFrame=frames;
            if (step.Motion?.Y<0) vertical=7;
            if (step.ActionId=="a_action") seed++;
            if (step.ActionId=="a_first") scale*=1.06;
            return Task.FromResult(true);
        }
        if (step.Motion is { } motion)
        {
            shift-=motion.X*gain;
            vertical-=motion.Y*gain;
        }
        if (step.ActionId is not null)
        {
            Assert.Equal("a_first",step.ActionId);
            Assert.InRange(step.PulseMs,100,240);
            Assert.InRange(Current.Anchor.U,.45,.55);
            walked++;
            if (!stuck) scale*=1.112;
            if (drift && walked==2) shift+=driftPixels;
        }
        if (cutOnMove || loseOnCorrection && step.Motion!=null && walked>0) seed++;
        return Task.FromResult(true);
    }
    private Task<string> Run(string input="Face the sign") =>
        new PlayVision(time,MotionTests.Window,map,this,new FixturePlanner(Plan),()=>live,
            (f,ct)=>Task.FromResult(new byte[]{137,80,78,71,13,10,26,10}),Move,(t,f,p)=>Task.CompletedTask)
            .RunAsync(input,true,default);

    [Theory]
    [InlineData(0,-51,1.1)]
    [InlineData(-93,58,.8)]
    [InlineData(-159,42,1.6)]
    public async Task CameraOnlyAlignsBothAxesWithoutMovingThePlayer(double dx,double dy,double sensitivity)
    {
        shift=dx;
        vertical=dy;
        gain=sensitivity;
        var outcome=await Run("Look at that sign");
        Assert.Contains("Aligned",outcome);
        Assert.InRange(Current.Anchor.U,.46,.54);
        Assert.InRange(Current.Anchor.V,.44,.56);
        Assert.InRange(decisions,1,2);
        Assert.Contains(sent,s=>s.Motion?.Y!=0);
        Assert.All(sent,s=>Assert.True(s.ActionId==null && s.Motion is {Valid:true}));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(-1)]
    public async Task VerticalCalibrationFailureStopsImmediately(double sensitivity)
    {
        shift=-93;
        vertical=46;
        gain=sensitivity;
        Assert.DoesNotContain("Aligned",await Run());
        Assert.Single(sent);
    }

    [Fact]
    public async Task AContradictoryVerticalDirectionNeverMovesTheCamera()
    {
        shift=-93;
        vertical=-40;
        response=()=>new(.99,"center",.98,.1,.02,"look_down",.95);
        Assert.DoesNotContain("Aligned",await Run());
        Assert.Empty(sent);
    }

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
    public async Task BlockedOrMotionlessSceneDoesNotCauseBlindForwardInput()
    {
        shift=-93;
        kind="approach";
        blocked=true;
        await Run("Walk to the sign");
        Assert.Empty(sent);
        blocked=false;
        stuck=true;
        var result=await Run("Walk to the sign");
        Assert.Single(sent);
        Assert.Contains("progress",result);
    }

    [Theory]
    [InlineData(0,false)]
    [InlineData(-93,true)]
    [InlineData(-158,false)]
    public async Task ApproachFromDifferentStartingAnglesRechecksBeforeStopping(double start,bool introduceDrift)
    {
        shift=start;
        kind="approach";
        drift=introduceDrift;
        var result=await Run("Walk to the sign");
        Assert.Contains("near",result);
        Assert.InRange(walked,4,5);
        Assert.InRange(decisions,2,4);
        Assert.True(frames>sent.Count);
        if (introduceDrift) Assert.Contains(sent,s=>s.Motion?.X>0);
        Assert.All(sent,step=>Assert.True(step.Motion!=null || step.ActionId=="a_first"));
    }

    [Fact]
    public async Task DisagreementAtTheDestinationStopsWithoutAnArrivalClaim()
    {
        kind="approach";
        shift=-93;
        response=()=>new(.99,"center",.95,walked>=4?.96:.03,.02,"advance",.99);
        var result=await Run("Walk to the sign");
        Assert.DoesNotContain("near",result);
        Assert.Contains("Stopped",result);
        Assert.Equal(4,walked);
    }

    [Fact]
    public async Task ApproachCanCorrectAfterAnInitialTurnWithoutExhaustingTheImageBudget()
    {
        kind="approach";
        drift=true;
        driftPixels=25;
        var result=await Run("Walk to the sign");
        Assert.Contains("near",result);
        Assert.InRange(decisions,2,4);
        Assert.True(walked>=4);
        int turn=sent.FindIndex(s=>s.ActionId!=null);
        Assert.True(turn>0);
        Assert.Contains(sent.Skip(turn),s=>s.Motion?.X>0);
    }

    [Fact]
    public async Task LostViewDuringADriftCorrectionNeverResumesForwardTravel()
    {
        kind="approach";
        drift=true;
        driftPixels=-25;
        loseOnCorrection=true;
        Assert.Contains("lost",await Run("Walk to the sign"));
        Assert.Equal(2,walked);
        Assert.True(sent.Last().Motion?.X<0);
        Assert.Equal(2,decisions);
    }

    [Fact]
    public async Task LosingTheTargetDuringTravelIssuesNoSecondPulse()
    {
        shift=-93;
        kind="approach";
        cutOnMove=true;
        var result=await Run("Go towards the sign");
        Assert.Contains("lost",result);
        Assert.Single(sent);
    }

    [Fact]
    public async Task MissingInteractionControlDoesNotStartAnApproach()
    {
        kind="approach";
        after="interact";
        string result=await Run("Walk to the sign and open it");
        Assert.Empty(sent);
        Assert.Contains("control",result);
    }

    [Theory]
    [InlineData("Walk to the sign and look up","look_up",.98,false,1)]
    [InlineData("Go inside the gateway","enter",.98,false,1)]
    [InlineData("Go inside the gateway","enter",.98,true,0)]
    [InlineData("Approach the box and interact with it","interact",.98,true,1)]
    [InlineData("Walk to the door and open it","interact",.56,false,0)]
    public async Task OnlyOneRequestedFollowUpAfterVisibleProgress(string request,string finish,double certainty,bool obstacle,int expected)
    {
        shift=-93;
        map=map with {Actions=[..map.Actions,new("a_action","interact","Use","hand",[],new("MouseRight","tap",0),"manual",true)]};
        kind="approach";
        after=finish;
        ready=certainty;
        blockedAtEnd=obstacle;
        var outcome=await Run(request);
        Assert.Equal(expected,finishes);
        Assert.True(walked>=4);
        Assert.True(decisions<=4);
        if (expected==1) Assert.True(frames>lastFinishFrame);
        else Assert.Contains("Stopped",outcome);
    }

    [Fact]
    public async Task CancellationDuringDecisionsRevokesAllSteps()
    {
        response=()=>{live=false;return new(.99,"right",.98,.1,.02,"turn_right",.99);};
        await Assert.ThrowsAnyAsync<OperationCanceledException>(()=>Run());
        Assert.Empty(sent);
    }
}
