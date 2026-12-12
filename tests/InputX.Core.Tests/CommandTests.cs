using InputX.Core;

namespace InputX.Core.Tests;

public sealed class CommandTests
{
    private static readonly TargetLease Window = new(Guid.NewGuid(), 1, 2, 3, new(0,0,800,500), 96, 1);
    private static readonly Tile Forward = new("a_north", "forward", "Advance", "forward", ["move on"], new("R","tap",0),"manual",true);
    private static readonly Tile Backward = new("a_south","backward","Reverse","backward",[],new("Y","tap",0),"manual",true);
    private static readonly Tile Jump = new("a_lift","jump","Hop","jump",[],new("U","tap",0),"manual",true);
    private static readonly Profile Original = new(1,"p_demo","Panel",1,[Forward,Backward,Jump]);

    [Theory]
    [InlineData("Walk forward.", "a_north")]
    [InlineData("Please move backwards", "a_south")]
    [InlineData("CAN you jump?", "a_lift")]
    [InlineData("move on", "a_north")]
    [InlineData("advance", "a_north")]
    public void BasicPhrasesResolveOnlyReviewedLocalTiles(string text, string expected)
    {
        var plan=GameCommands.Basic(text,Original);
        Assert.Equal(expected,plan?.ActionId);
        Assert.Null(GameCommands.Basic(text,new Teaching(Original).Map));
    }

    [Theory]
    [InlineData("press R")]
    [InlineData("advance and then jump")]
    [InlineData("walk forward forever")]
    [InlineData("move on; paste")]
    [InlineData("Open inventory")]
    [InlineData("go to a marker")]
    public void NeverExtractAKeyOrPartialAction(string input) => Assert.Null(GameCommands.Basic(input,Original));

    [Fact]
    public void CommandTimingIsAnExplicitSessionCopy()
    {
        var profile = GameCommands.ForSession(Original);
        Assert.Equal(new Binding("R","hold",240),profile.Actions[0].Binding);
        Assert.Equal(new Binding("U","hold",200),profile.Actions[2].Binding);
        Assert.Equal("tap",Original.Actions[0].Binding.Mode);
        Assert.All(profile.Actions,t=>Assert.False(t.Verified));
        Assert.Equal("MouseLeft",GameCommands.ForSession(Original with {Actions=[Forward with {Binding=new("MouseLeft","tap",0)}]}).Actions[0].Binding.Code);
    }

    [Theory]
    [InlineData("Turn left", -1,0)]
    [InlineData("Turn right", 1,0)]
    [InlineData("look up", 0,-1)]
    [InlineData("Look down.", 0,1)]
    public void SmallCameraNudgesAreLocalAndSingleAxis(string text,int dx,int dy)
    {
        var move=GameCommands.Basic(text,Original)?.Motion;
        Assert.True(move is {Valid:true});
        Assert.Equal(dx,Math.Sign(move.Value.X));
        Assert.Equal(dy,Math.Sign(move.Value.Y));
    }

    [Fact]
    public void CommandsRequireOptInAnActiveTicketAndFiniteLimits()
    {
        var clock=new ManualClock();
        var policy=new ApprovalPolicy(clock);
        policy.Configure(Window,Original,PlayMode.Assist);
        Assert.True(policy.Arm(true,true));
        Assert.Null(policy.BeginCommand(policy.Generation));
        policy.Configure(Window,Original,PlayMode.Assist,allowCommands:true);
        Assert.True(policy.Arm(true,true));
        Assert.Null(policy.BeginCommand(policy.Generation-1));
        var command=Assert.IsType<CommandTicket>(policy.BeginCommand(policy.Generation));
        Assert.Null(policy.BeginCommand(policy.Generation));
        Assert.Null(policy.Direct(Forward.Id));
        Assert.Null(policy.Step(command,new("a_mystery")));
        Assert.Null(policy.Step(command,new(Forward.Id,new(1,0))));
        Assert.Null(policy.Step(command,new(null,new(1,-1))));
        Assert.Null(policy.Step(command,new(null,new(0,0))));
        Assert.Null(policy.Step(command,new(null,new(int.MinValue,0))));
        Assert.Null(policy.Step(command,new(null,new(0,49))));
        var nudge=Assert.IsType<Permit>(policy.Step(command,new(null,new(3,0))));
        Assert.Null(policy.Step(command,new(Jump.Id)));
        Assert.True(policy.Consume(nudge));
        policy.Finish(nudge);
        for(int i=1;i<CommandTicket.MaxActions;i++)
        {
            var next=Assert.IsType<Permit>(policy.Step(command,new(Forward.Id)));
            Assert.True(policy.Consume(next));
            policy.Finish(next);
        }
        Assert.Null(policy.Step(command,new(Forward.Id)));
        policy.EndCommand(command);
        var fresh=Assert.IsType<CommandTicket>(policy.BeginCommand(policy.Generation));
        Assert.Null(policy.Step(command,new(Forward.Id)));
        clock.Milliseconds=CommandTicket.TimeoutMs;
        Assert.Null(policy.Step(fresh,new(Forward.Id)));
        policy.Stop();
        Assert.True(policy.Arm(true,true));
        Assert.Null(policy.Step(fresh,new(Forward.Id)));
    }
}
