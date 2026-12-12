namespace InputX.Windows.Tests;

public class GestureTests
{
    [Fact]
    public void OneTouchOneCommit()
    {
        var g = new Gesture();
        Assert.Equal(Phase.Pressed,g.Down(7,"one",false,false));
        Assert.Equal(Phase.None,g.Down(8,"two",false,false));
        Assert.Equal(Phase.None,g.Up(8,"two"));
        Assert.Equal(Phase.Commit,g.Up(7,"one"));
        Assert.Equal(Phase.None,g.Up(7,"one"));
        Assert.True(Gesture.Promoted(unchecked((nint)0xff515780)));
    }

    [Fact]
    public void SlidingChangingOrLosingCaptureCancels()
    {
        var g = new Gesture();
        g.Down(1,"tile",false,false);
        g.Move(1,null);
        Assert.Equal(Phase.None,g.Up(1,"tile"));
        g.Down(1,"tile",false,false);
        Assert.Equal(Phase.None,g.Up(1,"other"));
        Assert.Equal(Phase.Hold,g.Down(3,"hold",true,false));
        Assert.Equal(Phase.Lift,g.Cancel());
        Assert.Equal(Phase.None,g.Up(3,"hold"));
    }

    [Fact]
    public void SecondPointerStopInterrupts()
    {
        var g = new Gesture();
        g.Down(3,"hold",true,false);
        Assert.Equal(Phase.Stop,g.Down(4,"stop",false,true));
        Assert.Equal(Phase.None,g.Up(3,"hold"));
    }
}
