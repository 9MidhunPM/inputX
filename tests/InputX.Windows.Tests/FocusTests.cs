using InputX.Windows;

namespace InputX.Windows.Tests;

public sealed class FocusTests
{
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
    public void RailNeverGetsAnEditorException()
    {
        var focus = new CommandFocus(11, 0);
        Assert.False(focus.Allows(0));
        Assert.False(focus.Allows(22));
        Assert.True(focus.Allows(11));
        Assert.False(focus.Start(11));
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
