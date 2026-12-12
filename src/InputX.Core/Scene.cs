namespace InputX.Core;

public static class Scene
{
    /// Strip borders, title and any non-client pixels before encoding. Never refresh the timestamp on a copy.
    public static Frame Client(Frame source)
    {
        var client=source.Lease.Client;
        var origin=source.ScreenOrigin;
        if (!origin.HasValue && client.Width==source.Width && client.Height==source.Height)
            origin=new(client.X,client.Y);
        SafeJson.Require(origin.HasValue,"Unable to verify window borders.");
        RectI area=new(client.X-origin.Value.X,client.Y-origin.Value.Y,client.Width,client.Height);
        SafeJson.Require(area.Inside(source.Bounds),"The game view changed size.");
        return new(source.Lease,source.Id,source.Timestamp,client.Width,client.Height,source.Crop(area,[]),new(client.X,client.Y));
    }

    public static Pixel Point(Frame frame,Mark mark) =>
        new(Math.Clamp((int)(frame.Width*mark.U),0,frame.Width-1),Math.Clamp((int)(frame.Height*mark.V),0,frame.Height-1));

    public static RectI Region(Frame frame,NormalBox box)
    {
        var a=Point(frame,new(box.Left,box.Top));
        var b=Point(frame,new(box.Right,box.Bottom));
        return Projection.Between(a,b);
    }

    public static bool SameView(Frame previous,Frame current, VisualPlan plan,long now)
    {
        if (!current.Fresh(previous.Lease,now) || previous.Id>=current.Id || previous.Timestamp>current.Timestamp ||
            previous.ScreenOrigin!=current.ScreenOrigin || previous.Bounds!=current.Bounds) return false;
        if (!SamePixels(previous,current,current.Bounds,.09)) return false;
        if (plan.Kind=="act") return true;
        var point=Point(current,plan.Anchor);
        return SamePixels(previous,current,Region(current,plan.Box),.11) &&
            SamePixels(previous,current,PointGrid.Around(current.Bounds,point,current.Width/12,current.Height/9),.13);
    }

    private static bool SamePixels(Frame a,Frame b,RectI bounds,double maxChanged)
    {
        var first=a.Pixels;
        var second=b.Pixels;
        int count=0,changed=0;
        for (int y=bounds.Y;y<bounds.Y+bounds.Height;y+=Math.Max(1,bounds.Height/54))
        for (int x=bounds.X;x<bounds.X+bounds.Width;x+=Math.Max(1,bounds.Width/88))
        {
            int i=4*(y*b.Width+x);
            if (Math.Abs(first[i]-second[i])+Math.Abs(first[i+1]-second[i+1])+Math.Abs(first[i+2]-second[i+2])>78) changed++;
            count++;
        }
        return count>=16 && changed<=maxChanged*count;
    }

    /// A visual estimate can narrow a submitted intention, never broaden it into new capabilities.
    public static bool Permits(string request,VisualPlan plan)
    {
        if (plan.Confidence is not (>=.78 and <=1)) return false;
        string text=GameCommands.Normal(request);
        if (text.Length==0 || GameCommands.IsStop(text)) return false;
        string verb=text.Split(' ')[0];
        if (plan.Kind=="locate") return plan.After=="none";
        if (plan.After!="none")
        {
            if (plan.Kind!="approach" || text.Contains(" THEN ") || text.Contains(';')) return false;
            var clauses=text.Split(" AND ",StringSplitOptions.None);
            string? second=clauses.Length==2 ? clauses[1] : null;
            bool requested=plan.After switch
            {
                "interact"=>second is "OPEN IT" or "INTERACT WITH IT" or "INTERACT" or "USE IT",
                "look_up"=>second=="LOOK UP",
                "enter"=>clauses.Length==1 && (text.StartsWith("GO INSIDE ",StringComparison.Ordinal) || verb=="ENTER"),
                _=>false
            };
            if (!requested) return false;
        }
        return plan.Kind switch
        {
            "face"=>verb is "LOOK" or "TURN" or "FACE" or "POINT" or "CENTER" or "CENTRE" or "FOCUS",
            "approach"=>verb is "WALK" or "MOVE" or "GO" or "APPROACH" or "HEAD" or "GET" or "STEP" or "ENTER",
            "follow"=>verb=="FOLLOW",
            "act"=>verb is "JUMP" or "HOP" or "OPEN" or "USE" or "INTERACT" or "STRAFE" or "BACK" or "TAKE",
            _=>false
        };
    }
}
