using System;
using System.Runtime.InteropServices;
using System.Text;

namespace MessengerDock {
    public static class BlueDialClient {
        public const string DisplayName="Phone";
        const string PackageFamily="Local.BlueDial_bs721gfw7vrvt";
        const string ApplicationId=PackageFamily+"!App";

        [DllImport("user32.dll",CharSet=CharSet.Unicode)]
        static extern int GetClassName(IntPtr window,StringBuilder name,int maximum);
        [DllImport("kernel32.dll")]
        static extern IntPtr OpenProcess(uint access,bool inherit,int processId);
        [DllImport("kernel32.dll")]
        static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        static extern int GetPackageFamilyName(IntPtr process,ref uint length,[Out] StringBuilder name);

        public static bool IsMainWindow(IntPtr window) {
            if(window==IntPtr.Zero)return false;
            var className=new StringBuilder(64);
            if(GetClassName(window,className,className.Capacity)==0 || className.ToString()!="BlueDialWindow")return false;
            int pid;
            if(Native.GetWindowThreadProcessId(window,out pid)==0)return false;
            var process=OpenProcess(0x1000,false,pid); // PROCESS_QUERY_LIMITED_INFORMATION
            if(process==IntPtr.Zero)return false;
            try {
                uint length=0;
                if(GetPackageFamilyName(process,ref length,null)!=122 || length!=PackageFamily.Length+1)return false;
                var family=new StringBuilder((int)length);
                return GetPackageFamilyName(process,ref length,family)==0 &&
                    String.Equals(family.ToString(),PackageFamily,StringComparison.OrdinalIgnoreCase);
            } finally { CloseHandle(process); }
        }

        [ComImport,Guid("2E941141-7F97-4756-BA1D-9DECDE894A3D"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        interface IApplicationActivationManager {
            void ActivateApplication([MarshalAs(UnmanagedType.LPWStr)] string applicationId,
                [MarshalAs(UnmanagedType.LPWStr)] string arguments,uint options,out uint processId);
        }
        [ComImport,Guid("45BA127D-10A8-46EA-8AB7-56EA9078943C")]
        class ApplicationActivationManager {}

        public static void Launch() {
            // Activation through the registered app retains its Windows calling identity.
            IApplicationActivationManager manager=null;
            try {
                manager=(IApplicationActivationManager)new ApplicationActivationManager();
                uint processId;
                manager.ActivateApplication(ApplicationId,"--messenger-dock",0,out processId);
            } catch(COMException error) {
                throw new InvalidOperationException("Windows could not start Phone (0x"+error.ErrorCode.ToString("X8")+
                    "). Run Start Phone.cmd from the app folder, then choose Retry.",error);
            } finally {
                if(manager!=null)Marshal.ReleaseComObject(manager);
            }
        }
    }
}
