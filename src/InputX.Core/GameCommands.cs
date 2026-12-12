namespace InputX.Core;

public readonly record struct CameraMove(int X,int Y)
{
    public bool Valid => X is >= -48 and <= 48 && Y is >= -48 and <= 48 && (X==0)!=(Y==0);
}

public sealed record GameStep(string? ActionId, CameraMove? Motion=null, int PulseMs=0);

/// Only the current policy can mint and recognise this submission. Never serialized or sent to a model.
public sealed class CommandTicket
{
    public const int TimeoutMs = 40_000;
    public const int MaxActions = 32;
    internal CommandTicket(long now) => Started = now;
    internal long Started { get; }
    internal int Actions, HeldMs;
    internal bool Current(long now) => now-Started is >=0 and < TimeoutMs;
}

public static class GameCommands
{
    public const int CameraUnit=16;

    // Show the timed version in the command bar before the user arms. Keep the rail profile intact.
    public static Profile ForSession(Profile source)
    {
        Profiles.Validate(source);
        return source with { Actions=[..source.Actions.Select(a=>
        {
            var duration=a.Slot switch
            {
                "forward" or "backward" or "left" or "right"=>240,
                "jump"=>200,
                _=>0
            };
            var binding=a.Binding;
            if (duration>0 && binding.Mode=="tap" && !binding.Mouse) binding=new(binding.Code,"hold",duration);
            return a with {Binding=binding, Verified=false};
        })] };
    }

    public static string Normal(string input)
    {
        if (!SafeJson.Text(input,240)) return "";
        var text=SafeJson.Phrase(input).TrimEnd('.','!','?').TrimEnd();
        foreach (string prefix in new[]{"CAN YOU ","COULD YOU ","PLEASE "})
            if (text.StartsWith(prefix,StringComparison.Ordinal)) text=text[prefix.Length..];
        return text;
    }

    public static GameStep? Basic(string input,Profile map)
    {
        var text=Normal(input);
        if (text.Length==0 || IsStop(text)) return null;
        var exact=Communication.Resolve(text,map.Actions);
        var slot=text switch
        {
            "MOVE FORWARD" or "MOVE FORWARDS" or "WALK FORWARD" or "WALK FORWARDS" or "GO FORWARD" or
            "FORWARD" or "WALK AHEAD" or "MOVE AHEAD" or "STEP FORWARD"=>"forward",
            "MOVE BACK" or "MOVE BACKWARD" or "MOVE BACKWARDS" or "WALK BACK" or "WALK BACKWARD" or
            "WALK BACKWARDS" or "BACK UP" or "GO BACK" or "STEP BACK"=>"backward",
            "MOVE LEFT" or "STRAFE LEFT" or "STEP LEFT"=>"left",
            "MOVE RIGHT" or "STRAFE RIGHT" or "STEP RIGHT"=>"right",
            "JUMP" or "HOP"=>"jump",
            "USE" or "INTERACT"=>"interact",
            "OPEN INVENTORY" or "INVENTORY" or "SHOW INVENTORY"=>"open",
            _=>null
        };
        var mapped=map.Actions.SingleOrDefault(t=>t.Verified && t.Slot==slot);
        if (mapped!=null && exact!=null && exact.Id!=mapped.Id) return null;
        CameraMove? move=text switch
        {
            "TURN LEFT" or "LOOK LEFT"=>new(-CameraUnit,0),
            "TURN RIGHT" or "LOOK RIGHT"=>new(CameraUnit,0),
            "LOOK UP" or "TILT UP"=>new(0,-CameraUnit),
            "LOOK DOWN" or "TILT DOWN"=>new(0,CameraUnit),
            _=>null
        };
        if (move!=null) return exact==null ? new(null,move) : null;
        return (exact??mapped) is { } chosen ? new(chosen.Id) : null;
    }

    public static bool IsStop(string text) => Normal(text) is "STOP" or "STOP NOW" or "CANCEL" or "HALT";

    public static bool RequestedRole(string text,Tile tile)
    {
        string phrase=Normal(text);
        if (phrase.Contains(" AND ") || phrase.Contains(" THEN ")) return false;
        return phrase.Split(' ')[0] switch
        {
            "JUMP" or "HOP"=>tile.Slot=="jump",
            "INTERACT" or "USE"=>tile.Slot=="interact",
            "OPEN"=>tile.Slot=="open" && phrase.Contains("INVENTORY"),
            "STRAFE"=>tile.Slot=="left" && phrase.Contains("LEFT") || tile.Slot=="right" && phrase.Contains("RIGHT"),
            "BACK"=>tile.Slot=="backward",
            _=>false
        };
    }
}
