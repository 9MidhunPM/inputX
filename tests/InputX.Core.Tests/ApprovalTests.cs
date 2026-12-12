using InputX.Core;

namespace InputX.Core.Tests;

public class ApprovalTests
{
    private readonly ManualClock time = new();
    private static readonly TargetLease Target = new(Guid.NewGuid(), 5, 8, 902, new(0,0,900,500), 96, 1);
    private static readonly Tile Action = new("a_dock", "custom", "Bell", "bell", [], new("K", "tap", 0), "manual", true);
    private static readonly Profile Map = new(1, "p_test", "Local", 1, [Action]);

    [Fact]
    public void PracticeRecordsOnceAndStaysSeparate()
    {
        var sink = new RecordingSink();
        Assert.True(sink.Record(1, null));
        Assert.False(sink.Record(1, null));
        Assert.Equal(1, sink.Count);
        sink.FailNext = true;
        Assert.False(sink.Record(2, Action));
        Assert.Equal(1, sink.Count);
    }

    [Fact]
    public void StartsDisarmedAndRequiresFreshVerifiedAssistAndAllGuards()
    {
        var policy = new ApprovalPolicy(time);
        Assert.False(policy.Armed);
        Assert.Null(policy.Direct(Action.Id));
        foreach (var mode in Enum.GetValues<PlayMode>())
        foreach (var hotkey in new[] { true, false })
        foreach (var focus in new[] { true, false })
        foreach (var verified in new[] { true, false })
        {
            policy.Configure(Target, Map with { Actions = [Action with { Verified = verified }] }, mode);
            Assert.False(policy.Armed);
            Assert.Equal(mode == PlayMode.Assist && hotkey && focus && verified, policy.Arm(hotkey, focus));
            if (!policy.Armed) Assert.Null(policy.Direct(Action.Id));
        }
    }

    [Fact]
    public void OnlyExplicitConfirmationCanConsumeLatestPreview()
    {
        var policy = Ready();
        var first = policy.BeginRequest();
        var second = policy.BeginRequest();
        Assert.False(policy.Preview(first, Action.Id));
        Assert.False(policy.Preview(second, "a_ffff"));
        var latest = policy.BeginRequest();
        Assert.True(policy.Preview(latest, Action.Id));
        Assert.Null(policy.Direct(Action.Id));
        var permit = policy.Confirm(latest);
        Assert.NotNull(permit);
        Assert.Null(policy.Confirm(latest));
        Assert.Null(policy.Direct(Action.Id));
        Assert.True(policy.Consume(permit));
        Assert.False(policy.Consume(permit));
        policy.Finish(permit);
        Assert.NotNull(policy.Direct(Action.Id));
    }

    [Fact]
    public void ExpiryRebindingAndTargetLossRevokeAuthority()
    {
        var policy = Ready();
        var old = policy.Direct(Action.Id)!;
        time.Milliseconds += 501;
        Assert.False(policy.Consume(old));
        policy.Stop();
        var request = policy.BeginRequest();
        policy.Configure(Target with { Id = Guid.NewGuid() }, Map with { Revision = 2 }, PlayMode.Assist);
        Assert.True(policy.Arm(true, true));
        Assert.False(policy.Preview(request, Action.Id));
        var permit = policy.Direct(Action.Id)!;
        policy.Stop();
        Assert.False(policy.Current(permit));
        Assert.False(policy.Consume(permit));
        Assert.Null(policy.Direct(Action.Id));
    }

    [Fact]
    public void RandomisedSessionsNeverResurrectStoppedWork()
    {
        for (int seed = 0; seed < 1000; seed++)
        {
            var rand = new Random(seed);
            var policy = Ready();
            var generation = policy.Generation;
            for (int i = 0; i < 32; i++)
            {
                var request = policy.BeginRequest();
                if (rand.Next(2) == 0) policy.Stop();
                var permit = rand.Next(2) == 0 ? policy.Direct(Action.Id) :
                    policy.Preview(request, Action.Id) ? policy.Confirm(request) : null;
                var elapsed = rand.Next(900);
                time.Milliseconds += elapsed;
                if (rand.Next(2) == 0) policy.Stop();
                if (permit != null)
                {
                    Assert.Equal(policy.Armed && elapsed <= 500, policy.Consume(permit));
                    Assert.False(policy.Consume(permit));
                    policy.Finish(permit);
                }
                Assert.True(policy.Generation >= generation, $"Seed {seed}");
                generation = policy.Generation;
                policy.Stop();
                Assert.False(policy.Preview(request, Action.Id));
                policy.Arm(true, true);
            }
        }
    }

    private ApprovalPolicy Ready()
    {
        var policy = new ApprovalPolicy(time);
        policy.Configure(Target, Map, PlayMode.Assist);
        Assert.True(policy.Arm(true, true));
        return policy;
    }
}

public sealed class ManualClock : IClock
{
    public long Milliseconds { get; set; }
}
