using InputX.Core;

namespace InputX.Core.Tests;

public sealed class PlayVisionTests : IFrameSource
{
    private readonly TargetLease lease=new(Guid.NewGuid(),4,5,6,new(0,0,240,144),96,5);
    private readonly Profile map=new(1,"p_board","Pad",2,[new("a_first","forward","Advance","forward",[],new("H","hold",240),"manual",true)]);
    private readonly ManualClock time=new();
    private readonly VisualPlan plan=new("locate","bright sign","single landmark",.96,new(.32,.33,.56,.71),new(.44,.55),"","none");
    private int stills,calls,marks,sends;
    private bool current=true;
    private bool cut;
    private bool failed;
    public Task<Frame> CaptureAsync(TargetLease target,CancellationToken token)
    {
        if (failed) throw new InvalidOperationException("Private capture detail");
        Assert.Equal(lease,target);
        byte[] data=new byte[240*144*4];
        new Random(cut && stills>0 ? 123 : 3).NextBytes(data);
        return Task.FromResult(new Frame(lease,++stills,time.Milliseconds,240,144,data));
    }

    private PlayVision Runner(Action? whileAway=null) => new(time,lease,map,this,new FixturePlanner(p=>
    {
        calls++;
        Assert.Equal(Analysis.Navigate,p.Task);
        whileAway?.Invoke();
        return new(Plan:plan);
    }),()=>current,(f,ct)=>Task.FromResult(new byte[]{137,80,78,71,13,10,26,10}),
    (step,observed,ct)=>{ sends++; return Task.FromResult(true); },
    (label,f,p)=>{ if (p!=null) marks++; return Task.CompletedTask; });

    [Fact]
    public async Task LocalisationOnlyMarksACurrentViewAndNeverMoves()
    {
        string outcome=await Runner().RunAsync("Find the sign",true,default);
        Assert.Contains("bright sign",outcome);
        Assert.Equal((2,1,1,0),(stills,calls,marks,sends));
    }

    [Fact]
    public async Task MissingLocalActionsAndInvalidRequestsNeverCaptureOrUpload()
    {
        foreach(var text in new[]{"Open inventory","Jump","Turn left","Stop moving","hold R","Press key T",
            "Do not move","Walk to the door but don't open it","Walk forever","Walk to the exit and then open chat"})
            await Runner().RunAsync(text,true,default);
        Assert.Equal((0,0,0,0),(stills,calls,marks,sends));
    }

    [Fact]
    public async Task AFailedCaptureAbortsBeforeUploadWithoutLeakingNativeDetails()
    {
        failed=true;
        var error=await Assert.ThrowsAsync<CaptureUnavailableException>(()=>Runner().RunAsync("Find the sign",true,default));
        Assert.DoesNotContain("Private",error.ToString());
        Assert.Equal((0,0,0),(calls,marks,sends));
    }

    [Fact]
    public async Task WithoutConsentThereAreNoCapturesOrRequests()
    {
        await Runner().RunAsync("Find the sign",false,default);
        Assert.Equal((0,0,0,0),(stills,calls,marks,sends));
    }

    [Fact]
    public async Task IgnoreLateAIIfRevokedOrSceneChanges()
    {
        await Assert.ThrowsAnyAsync<OperationCanceledException>(()=>Runner(()=>current=false).RunAsync("Find the sign",true,default));
        current=true;
        stills=0;
        cut=true;
        string outcome=await Runner().RunAsync("Look at the sign",true,default);
        Assert.Contains("changed",outcome);
        Assert.Equal((0,0),(marks,sends));
    }
}
