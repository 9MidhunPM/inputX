using System.Runtime.InteropServices;
using System.Security;

namespace InputX.Windows;

/// User-managed generic credential on this PC. The application never writes it to a configuration file.
public static class LocalCredential
{
    private const string Name="InputX/OpenAI";
    private const uint Generic=1;
    [StructLayout(LayoutKind.Sequential,CharSet=CharSet.Unicode)]
    private struct Credential
    {
        public uint Flags,Type;
        public string TargetName;
        public nint Comment;
        public long LastWrite;
        public int Size;
        public nint Blob;
        public uint Persist,Count;
        public nint Attributes,Alias;
        public string UserName;
    }
    [DllImport("advapi32",EntryPoint="CredReadW",CharSet=CharSet.Unicode,SetLastError=true)]
    private static extern bool Read(string name,uint type,uint flags,out nint data);
    [DllImport("advapi32",EntryPoint="CredWriteW",CharSet=CharSet.Unicode,SetLastError=true)]
    private static extern bool Write(ref Credential credential,uint flags);
    [DllImport("advapi32",EntryPoint="CredDeleteW",CharSet=CharSet.Unicode,SetLastError=true)]
    private static extern bool Delete(string name,uint type,uint flags);
    [DllImport("advapi32")] private static extern void CredFree(nint data);

    public static bool Stored
    {
        get
        {
            if (!Read(Name,Generic,0,out var data)) return false;
            CredFree(data);
            return true;
        }
    }

    public static string? Resolve()
    {
        var environment=Environment.GetEnvironmentVariable("OPENAI_API_KEY");
        if (!string.IsNullOrWhiteSpace(environment)) return environment;
        if (!Read(Name,Generic,0,out var data)) return null;
        try
        {
            var value=Marshal.PtrToStructure<Credential>(data);
            return value.Blob!=0 && value.Size is >0 and <=2560 && value.Size%2==0 ?
                Marshal.PtrToStringUni(value.Blob,value.Size/2) : null;
        }
        finally { CredFree(data); }
    }

    public static bool Save(SecureString secret)
    {
        if (secret.Length is < 1 or > 1280) return false;
        var memory=Marshal.SecureStringToGlobalAllocUnicode(secret);
        try
        {
            for (int i=0;i<secret.Length;i++)
                if (Marshal.ReadInt16(memory,i*2) is <33 or >126) return false;
            var value=new Credential
            {
                Type=Generic,TargetName=Name,UserName="InputX",Persist=2,Size=secret.Length*2,Blob=memory
            };
            return Write(ref value,0);
        }
        finally { Marshal.ZeroFreeGlobalAllocUnicode(memory); }
    }
    public static bool Forget() => Delete(Name,Generic,0) || Marshal.GetLastWin32Error()==1168;
}
