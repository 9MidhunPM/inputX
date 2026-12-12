using InputX.Core;

namespace InputX.Core.Tests;

public sealed class TeachingTests
{
    private static Tile New(string id, string slot, string key) => new(id,slot,slot,slot,[], new(key, "tap", 0),"manual",false);

    [Fact]
    public void TeachingRequiresPracticeBeforeThePlayerCanApprove()
    {
        var session = new Teaching(Profiles.Empty("First"));
        var tile = New("a_1000", "up", "N");
        session.Edit(tile with { Verified = true });
        Assert.False(session.Reviewed);
        Assert.False(session.Approve(tile.Id));
        var sink = new RecordingSink();
        Assert.True(session.Rehearse(tile.Id, sink, 1));
        Assert.True(session.Approve(tile.Id));
        Assert.True(session.Reviewed);
        var previous = session.Map.Revision;
        session.Edit(tile with { Binding = new("M","tap",0) });
        Assert.True(session.Map.Revision > previous);
        Assert.False(session.Reviewed);
        Assert.False(session.Approve(tile.Id));
        Assert.True(session.Rehearse(tile.Id, sink, 2));
        Assert.Equal("M", sink.Last!.Binding.Code);
        Assert.True(session.Approve(tile.Id));
        Assert.False(new Teaching(session.Map).Reviewed);
        session.Reject(tile.Id);
        Assert.False(session.Approve(tile.Id));
    }

    [Fact]
    public void SlotOrderSurvivesRemappedControls()
    {
        var a = New("a_1000", "up", "N");
        var b = New("a_1001", "left", "M");
        var first = new Teaching(Profiles.Empty("First") with { Actions=[a,b] });
        first.Move(b.Id, -1);
        var second = new Teaching(Profiles.Empty("Second") with { Actions=[a,b with { Binding=new("J","tap",0) }] });
        second.ApplyOrder(first.Map.Actions.Select(a => a.Slot));
        Assert.Equal("left",second.Map.Actions[0].Slot);
        Assert.Equal("J",second.Map.Actions[0].Binding.Code);
    }
}
