using InputX.Core;

namespace InputX.Core.Tests;

public sealed class SceneTests
{
    private static readonly TargetLease Lease=new(Guid.NewGuid(),5,2,3,new(-400,80,320,180),144,1);
    private static readonly NormalBox Box=new(.3,.2,.6,.8);
    private static readonly VisualPlan Plan=new("face","sign","striped sign",.95,Box,new(.43,.45),"","none");

    [Fact]
    public void CropOnlyTheSelectedClientAtTheOriginalCaptureTime()
    {
        var pixels=new byte[334*218*4];
        pixels.AsSpan().Fill(222);
        for(int y=0;y<180;y++) pixels.AsSpan(((31+y)*334+7)*4,320*4).Fill(14);
        using var source=new Frame(Lease,8,90,334,218,pixels,new(-407,49));
        using var result=Scene.Client(source);
        Assert.Equal(8,result.Id);
        Assert.Equal(90,result.Timestamp);
        Assert.Equal(new Pixel(-400,80),result.ScreenOrigin);
        Assert.Equal(320,result.Width);
        Assert.Equal(180,result.Height);
        Assert.True(result.Pixels.IndexOfAnyExcept((byte)14)<0);
    }

    [Fact]
    public void NoFallbackWhenFrameBordersAreUnknown()
    {
        using var unknown=new Frame(Lease,8,90,330,210,new byte[330*210*4]);
        Assert.Throws<InvalidDataException>(()=>Scene.Client(unknown));
        using var wrong=new Frame(Lease,8,90,330,210,new byte[330*210*4],new(300,0));
        Assert.Throws<InvalidDataException>(()=>Scene.Client(wrong));
    }

    [Fact]
    public void PreviousModelEvidenceNeedsANewMatchingObservation()
    {
        var data=new byte[320*180*4];
        new Random(32).NextBytes(data);
        using var before=new Frame(Lease,1,33,320,180,data);
        using var after=new Frame(Lease,2,5000,320,180,[..data]);
        Assert.True(Scene.SameView(before,after,Plan,5001));
        Assert.False(Scene.SameView(before,after,Plan,5251));
        Assert.False(Scene.SameView(after,after,Plan,5001));
        using var different=new Frame(Lease with {Id=Guid.NewGuid()},2,5000,320,180,[..data]);
        Assert.False(Scene.SameView(before,different,Plan,5001));
        byte[] changed=[..data];
        for(int y=36;y<144;y++) changed.AsSpan((y*320+96)*4,96*4).Clear();
        using var occluded=new Frame(Lease,3,5001,320,180,changed);
        Assert.False(Scene.SameView(before,occluded,Plan,5002));
    }

    [Theory]
    [InlineData("Find the arch","locate",true)]
    [InlineData("Look towards the arch","approach",false)]
    [InlineData("Walk to the arch","approach",true)]
    [InlineData("Walk to the arch","act",false)]
    [InlineData("Please face the arch","face",true)]
    [InlineData("Do not move","approach",false)]
    [InlineData("show the sign","act",false)]
    [InlineData("walk to the sign and open it","approach",true)]
    [InlineData("walk to the sign and open it","face",false)]
    [InlineData("follow the route","follow",true)]
    public void APlanCannotIncreaseThePlayersScope(string text,string kind,bool allowed) =>
        Assert.Equal(allowed,Scene.Permits(text,Plan with {Kind=kind}));

    [Fact]
    public void DeclinesExtraActionsAndUncertainTargets()
    {
        Assert.False(Scene.Permits("walk to the sign",Plan with {Kind="approach",After="interact"}));
        Assert.False(Scene.Permits("look at the sign",Plan with {Confidence=.5}));
    }

    [Theory]
    [InlineData("Walk to the arch and open it","interact",true)]
    [InlineData("Approach that crate and interact with it","interact",true)]
    [InlineData("Walk to the arch and open the menu","interact",false)]
    [InlineData("Walk to the arch and open it and look up","look_up",false)]
    [InlineData("Walk to the arch and look up","look_up",true)]
    [InlineData("Walk to the arch and stop before entering","enter",false)]
    [InlineData("Go inside the building","enter",true)]
    [InlineData("Go inside the building and take the item","enter",false)]
    [InlineData("Walk to the arch and do not open it","interact",false)]
    public void SecondActionStaysWithinTheTypedRequest(string text,string after,bool allowed) =>
        Assert.Equal(allowed,Scene.Permits(text,Plan with {Kind="approach",After=after}));
}
