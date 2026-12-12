using System.Text;
using System.Text.Json;
using InputX.Core;

namespace InputX.Core.Tests;

public class ProfileTests
{
    private static readonly string Example = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "../../../../../examples/profile.json"));
    private static Profile Parse(string text) => Profiles.Read(Encoding.UTF8.GetBytes(text));

    [Fact]
    public void ImportDropsIdentityAndTrust()
    {
        var profile = Parse(Example);
        Assert.All(profile.Actions, a => Assert.True(a.Verified));
        var imported = Profiles.Import(Profiles.Write(profile));
        Assert.NotEqual(profile.ProfileId, imported.ProfileId);
        Assert.All(imported.Actions, a => Assert.False(a.Verified));
        Assert.Equal("P", imported.Actions[0].Binding.Code);
    }

    [Theory]
    [InlineData("\"revision\": 1", "\"revision\": 1, \"revision\": 2")]
    [InlineData("\"name\":", "\"extra\":true,\"name\":")]
    [InlineData("\"schema_version\": 1", "\"schema_version\": 2")]
    [InlineData("\"tap\"", "\"hold\"")]
    [InlineData("\"duration_ms\": 0", "\"duration_ms\": 750")]
    [InlineData("\"P\"", "\"Alt+Tab\"")]
    [InlineData("\"P\"", "\"J\"")]
    [InlineData("\"right\"", "\"interact\"")]
    [InlineData("\"activate\"", "\" STOP \"")]
    [InlineData("\"activate\"", "\" MoVE  RIGHT \"")]
    [InlineData("Move right", "a\\u202eb")]
    [InlineData("\"hand\"", "\"file://my.png\"")]
    [InlineData("\"a_b6w2\"", "\"a_m2n8\"")]
    [InlineData("\"P\"", "null")]
    [InlineData("\"verified\": true", "\"verified\": null")]
    public void InvalidProfileRejected(string from, string to)
    {
        Assert.Contains(from, Example);
        Assert.Throws<InvalidDataException>(() => Parse(Example.Replace(from, to)));
    }

    [Fact]
    public void MalformedAndOversizeDataFailClosed()
    {
        Assert.Throws<InvalidDataException>(() => Profiles.Read([0xFF]));
        Assert.Throws<InvalidDataException>(() => Parse(Example.PadRight(65537)));
        Assert.Throws<InvalidDataException>(() => Parse(Example + "/* */"));
    }

    [Theory]
    [InlineData("K",49,false)]
    [InlineData("K",50,true)]
    [InlineData("K",750,true)]
    [InlineData("K",751,false)]
    [InlineData("MouseLeft",50,false)]
    public void OnlyBoundedKeyboardHolds(string code, int duration, bool expected)
        => Assert.Equal(expected, new Binding(code, "hold", duration).Valid);
}
