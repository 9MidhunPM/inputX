using InputX.Core;

namespace InputX.Core.Tests;

public class FrameTests
{
    private readonly TargetLease lease = new(Guid.NewGuid(),1,1,1234,new(-100,0,640,480),144,1);

    [Theory]
    [InlineData(900,500,660,400)]
    [InlineData(100,50,20,40)]
    [InlineData(1699,949,1299,759)]
    public void PreviewProjectsOnce(int x,int y,int px,int py) =>
        Assert.Equal(new Pixel(px,py),Projection.FromPreview(new(100,50,1600,900),new(20,40,1280,720),x,y));

    [Fact]
    public void ExcludeMarginsAndHandleNegativeOrigins()
    {
        Assert.Null(Projection.FromPreview(new(0,0,100,100),new(0,0,50,50),100,5));
        Assert.Null(Projection.FromPreview(new(0,0,0,10),new(0,0,1,1),0,0));
        Assert.Equal(new Pixel(25,25),Projection.FromPreview(new(-100,-200,100,100),new(0,0,50,50),-50,-150));
    }

    [Fact]
    public void ConsentCropMasksOnlyChosenPixelsAndRejectsOutOfBounds()
    {
        var raw=Enumerable.Repeat((byte)237,4*12*8).ToArray();
        using (var frame=new Frame(lease,1,13,12,8,raw))
        {
            Assert.Throws<InvalidDataException>(()=>frame.Crop(new(0,-1,1,1),[]));
            var masked=frame.Crop(new(2,3,5,4),[new(3,4,2,2)]);
            Assert.Equal(5*4*4,masked.Length);
            Assert.Equal(0,masked[24]);
            Assert.Equal(255,masked[27]);
            Assert.Equal(237,masked[0]);
            Assert.Equal(237,raw[24]);
            Assert.True(frame.Fresh(lease,263));
            Assert.False(frame.Fresh(lease,264));
            Assert.False(frame.Fresh(lease with {Dpi=96},14));
        }
        Assert.All(raw,b=>Assert.Equal(0,b));
    }
}
