using InputX.Core;

namespace InputX.Core.Tests;

/// Generated textures are confined to tests. Frame pairs carry no precomputed matches.
public sealed class MotionTests
{
    internal static readonly TargetLease Window=new(Guid.NewGuid(),1,2,3,new(0,0,520,300),96,1);
    internal static readonly VisualPlan Subject=new("face","sign","single clear sign",.98,new(.54,.22,.82,.76),new(.68,.49),"","none");
    internal static Frame Image(int id,double dx=0,double dy=0,double scale=1,int seed=9,bool stripe=false,long? time=null)
    {
        const int w=520,h=300;
        var data=new byte[w*h*4];
        int Hash(int x,int y)
        {
            if (stripe) return (x/4+y/4)%2==0?20:230;
            uint n=unchecked((uint)(x*531593+y*1778977+seed*946271));
            n^=n>>16;
            n*=0x7feb352d;
            n^=n>>15;
            return (int)(n%244);
        }
        for(int y=0;y<h;y++)
        for(int x=0;x<w;x++)
        {
            double u=((x-Subject.Anchor.U*w-dx)/scale+Subject.Anchor.U*w)/3;
            double v=((y-Subject.Anchor.V*h-dy)/scale+Subject.Anchor.V*h)/3;
            int i=(int)Math.Floor(u),j=(int)Math.Floor(v);
            double a=u-i,b=v-j;
            int c=(int)((1-a)*(1-b)*Hash(i,j)+a*(1-b)*Hash(i+1,j)+(1-a)*b*Hash(i,j+1)+a*b*Hash(i+1,j+1));
            int offset=(y*w+x)*4;
            data[offset]=data[offset+1]=data[offset+2]=(byte)c;
        }
        return new(Window,id,time??id*10,w,h,data,new(0,0));
    }

    [Theory]
    [InlineData(-14,1,1)]
    [InlineData(22,-3,1)]
    [InlineData(-17,1,.97)]
    [InlineData(1,5,1.08)]
    [InlineData(-3,-7,1.18)]
    public void LocalMatchesTrackPositionAndScale(double dx,double dy,double scale)
    {
        using var a=Image(1);
        using var b=Image(2,dx,dy,scale);
        var motion=SceneMotion.Measure(a,b,Subject,scale>1);
        Assert.NotNull(motion);
        Assert.InRange(motion.X*520,dx-2,dx+2);
        Assert.InRange(motion.Y*300,dy-2,dy+2);
        Assert.InRange(motion.Scale,scale-.035,scale+.035);
        var moved=motion.Update(Subject);
        Assert.InRange(moved.Anchor.U,Subject.Anchor.U+(dx-2)/520,Subject.Anchor.U+(dx+2)/520);
    }

    [Fact]
    public void FlatTexturesSceneCutsRepeatsAndReplayedFramesGiveNoPosition()
    {
        using var a=Image(1);
        using var b=Image(2,seed:51);
        using var blank=new Frame(Window,3,30,520,300,new byte[520*300*4]);
        using var repeat=Image(4,stripe:true);
        using var shifted=Image(5,dx:-9,stripe:true);
        Assert.Null(SceneMotion.Measure(a,a,Subject,false));
        Assert.Null(SceneMotion.Measure(a,b,Subject,false));
        Assert.Null(SceneMotion.Measure(a,blank,Subject,true));
        Assert.Null(SceneMotion.Measure(repeat,shifted,Subject,false));
    }

    [Fact]
    public void CalibrateFromTheFirstSmallTurnClampFurtherMotionAndRejectDrift()
    {
        var camera=new CameraCalibration();
        int first=camera.Nudge(.28);
        Assert.InRange(first,1,8);
        Assert.False(camera.Accept(first,new(.012,0,1,8)));
        Assert.False(camera.Accept(first,new(0,0,1,8)));
        Assert.False(camera.Accept(first,new(-.25,0,1,8)));
        Assert.True(camera.Accept(first,new(-.01,0,1,9)));
        var next=camera.Nudge(-.21);
        Assert.InRange(next,-48,-1);
        Assert.True(-next*.01/first<=.05);
        Assert.False(camera.Accept(next,new(.001,0,1,8)));
        Assert.Equal(0,camera.Nudge(.002));
    }
}
