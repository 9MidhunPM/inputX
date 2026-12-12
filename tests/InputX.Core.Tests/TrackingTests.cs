using InputX.Core;

namespace InputX.Core.Tests;

public sealed class TrackingTests
{
    private static readonly TargetLease Target=new(Guid.NewGuid(),1,2,3,new(-10,20,200,120),96,1);
    private static readonly Pixel Mark=new(100,60);
    private static Frame Image(int offset=0,bool repeat=false,bool blank=false,bool cut=false,long id=1)
    {
        byte[] data=new byte[200*120*4];
        var random = new Random(205);
        for(int y=0;y<120;y++)
        for(int x=0;x<200;x++)
        {
            int at=(y*200+x)*4;
            byte value=(byte)(cut ? 200 : 10);
            if (!blank && Math.Abs(y-60)<15 && Math.Abs(x-offset-100)<15) value=(byte)random.Next(255);
            data[at]=data[at+1]=data[at+2]=value;
        }
        if (repeat)
            for (int y=40;y<=80;y++) Buffer.BlockCopy(data,(y*200+80)*4,data,(y*200+113)*4,4*34);
        return new(Target,id,100+id,200,120,data,new(-10,20));
    }
    [Fact]
    public void StableRegionOnlyPassesWithANewFreshObservation()
    {
        var tracker=new PatchTracker();
        using var first=Image();
        using var same=Image(id:2);
        Assert.True(tracker.Unchanged(first,same,Mark,120));
        Assert.False(tracker.Unchanged(first,same,Mark,353));
        Assert.False(tracker.Unchanged(first,first,Mark,120));
        using var moved=Image(6,id:3);
        Assert.False(tracker.Unchanged(first,moved,Mark,120));
        using var cut=Image(cut:true,id:4);
        Assert.False(tracker.Unchanged(first,cut,Mark,121));
        Assert.False(tracker.Unchanged(first,same,new(1,2),120));
    }
    [Fact]
    public void FlatOccludedOrRepeatedPatchesAreAmbiguous()
    {
        var tracker=new PatchTracker();
        using var first=Image();
        using var blank=Image(blank:true,id:2);
        using var repeated=Image(repeat:true,id:2);
        Assert.Null(tracker.Match(first,blank,Mark,40));
        Assert.Null(tracker.Match(blank,first,Mark,40));
        Assert.Null(tracker.Match(first,repeated,Mark,40));
    }

    [Fact]
    public void CorrectDisplacementIsLocalEvidenceOnly()
    {
        using var first=Image();
        using var moved=Image(-7,id:2);
        var result=new PatchTracker().Match(first,moved,Mark,15);
        Assert.NotNull(result);
        Assert.Equal(new Pixel(93,60),result.At);
    }

    [Theory]
    [InlineData(0,0,49,29)]
    [InlineData(1,1,149,89)]
    public void GridSubdivides(int r,int c,int x,int y)
    {
        var box=PointGrid.Cell(new(0,0,200,120),r,c,2);
        Assert.Equal(new Pixel(x,y),PointGrid.Center(box));
    }
}
