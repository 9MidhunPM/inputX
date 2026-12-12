using InputX.Windows;

namespace InputX.Windows.Tests;

public sealed class FocusTests
{
    [Theory]
    [InlineData(0x2B1,7,true)]
    [InlineData(0x2B1,8,true)]
    [InlineData(0x218,4,true)]
    [InlineData(0x218,18,true)]
    [InlineData(0x218,10,false)]
    [InlineData(0x2E0,0,true)]
    [InlineData(0x7E,0,true)]
    [InlineData(0x11,0,true)]
    [InlineData(0x200,0,false)]
    public void LockPowerDisplayAndLogoffRevokeTheSession(int msg,int code,bool expected) =>
        Assert.Equal(expected,SessionNotifications.Interrupts((uint)msg,code));

    [Fact]
    public void OnlyTheTargetIsAllowedWhileMoving()
    {
        var focus = new CommandFocus(11, 22);
        Assert.True(focus.Allows(11));
        Assert.True(focus.Allows(22));
        Assert.False(focus.Allows(33));
        Assert.False(focus.Allows(0));
        Assert.False(focus.Start(22));
        Assert.True(focus.Start(11));
        Assert.False(focus.Start(11));
        Assert.True(focus.Allows(11));
        Assert.False(focus.Allows(22));
        Assert.False(focus.Allows(33));
        focus.Finish();
        Assert.True(focus.Allows(22));
    }

    [Fact]
    public void TypingCannotSilentlyReturnToTheGameOrStartMovement()
    {
        var focus=new CommandFocus(11,22);
        Assert.False(focus.Edit(11));
        Assert.False(focus.Edit(33));
        Assert.True(focus.Edit(22));
        Assert.False(focus.Allows(11));
        Assert.True(focus.Allows(22));
        Assert.False(focus.Start(11));
        Assert.False(focus.Leave(11));
        Assert.False(focus.Leave(33));
        Assert.True(focus.Leave(22));
        Assert.True(focus.Allows(11));
        Assert.True(focus.Start(11));
        Assert.False(focus.Edit(22));
        Assert.False(focus.Leave(22));
        Assert.False(focus.Allows(22));
    }

    [Fact]
    public void RailNeverGetsAnEditorException()
    {
        var focus = new CommandFocus(11, 0);
        Assert.False(focus.Allows(0));
        Assert.False(focus.Allows(22));
        Assert.True(focus.Allows(11));
        Assert.False(focus.Start(11));
        Assert.False(focus.Edit(0));
        Assert.False(focus.Leave(0));
    }

    [Theory]
    [InlineData(10, 0, 8, true)]
    [InlineData(10, 0, 10, false)]
    [InlineData(10, 8, 8, false)]
    [InlineData(10, 0, 12, false)]
    [InlineData(10, 0, 0, true)]
    public void CommandShortcutReservesItsOwnChord(int stop, int scan, int bar, bool valid) =>
        Assert.Equal(valid, SafetyLoop.ValidShortcuts(stop, scan, bar));
}
