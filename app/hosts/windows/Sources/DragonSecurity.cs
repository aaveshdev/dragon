using System;
using System.Collections.Generic;
using System.Net.NetworkInformation;
using System.Runtime.InteropServices;
using System.Text;

namespace DragonRuntime
{
    // Secure storage in the Windows Credential Manager, and connectivity.
    internal static class DragonSecurity
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        struct Credential
        {
            public int Flags;
            public int Type;
            public string TargetName;
            public string Comment;
            public System.Runtime.InteropServices.ComTypes.FILETIME LastWritten;
            public int CredentialBlobSize;
            public IntPtr CredentialBlob;
            public int Persist;
            public int AttributeCount;
            public IntPtr Attributes;
            public string TargetAlias;
            public string UserName;
        }

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredWriteW(ref Credential credential, int flags);
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredReadW(string target, int type, int flags, out IntPtr credential);
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool CredDeleteW(string target, int type, int flags);
        [DllImport("advapi32.dll")]
        static extern void CredFree(IntPtr buffer);

        const int Generic = 1;
        const int LocalMachine = 2;
        const int NotFound = 1168;

        static string Target(string key) =>
            "Dragon/" + System.Reflection.Assembly.GetEntryAssembly()?.GetName().Name + "/" + key;

        static bool Set(string key, string value)
        {
            var bytes = Encoding.UTF8.GetBytes(value);
            if (bytes.Length > 2560) return false;     // the Credential Manager's limit
            var blob = Marshal.AllocHGlobal(bytes.Length + 1);
            try
            {
                Marshal.Copy(bytes, 0, blob, bytes.Length);
                var item = new Credential
                {
                    Type = Generic, TargetName = Target(key), CredentialBlob = blob,
                    CredentialBlobSize = bytes.Length, Persist = LocalMachine, UserName = Environment.UserName
                };
                return CredWriteW(ref item, 0);
            }
            finally { Marshal.FreeHGlobal(blob); }
        }

        static string Get(string key)
        {
            if (!CredReadW(Target(key), Generic, 0, out var found)) return null;
            try
            {
                var item = Marshal.PtrToStructure<Credential>(found);
                var bytes = new byte[item.CredentialBlobSize];
                if (bytes.Length > 0) Marshal.Copy(item.CredentialBlob, bytes, 0, bytes.Length);
                return Encoding.UTF8.GetString(bytes);
            }
            finally { CredFree(found); }
        }

        static Dictionary<string, object> Network()
        {
            string type = "none";
            if (NetworkInterface.GetIsNetworkAvailable())
            {
                type = "other";
                foreach (var card in NetworkInterface.GetAllNetworkInterfaces())
                {
                    if (card.OperationalStatus != OperationalStatus.Up || card.GetIPProperties().GatewayAddresses.Count == 0) continue;
                    if (card.NetworkInterfaceType == NetworkInterfaceType.Wireless80211) { type = "wifi"; break; }
                    if (card.NetworkInterfaceType == NetworkInterfaceType.Ethernet) type = "ethernet";
                }
            }
            return new Dictionary<string, object> { ["online"] = type != "none", ["type"] = type };
        }

        static Dictionary<string, object> Ok(bool ok) => new Dictionary<string, object> { ["ok"] = ok };

        public static object Handle(string method, string key, string value)
        {
            switch (method)
            {
                case "secure.set": return Ok(Set(key, value));
                case "secure.get": return new Dictionary<string, object> { ["value"] = Get(key) };
                case "secure.remove": return Ok(CredDeleteW(Target(key), Generic, 0) || Marshal.GetLastWin32Error() == NotFound);
                case "network.status": return Network();
                case "biometric.available": return new Dictionary<string, object> { ["available"] = false };
                default: return new Dictionary<string, object> { ["ok"] = false, ["error"] = "not supported on Windows yet" };
            }
        }
    }
}
