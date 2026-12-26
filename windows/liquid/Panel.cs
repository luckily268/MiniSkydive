using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// The only transport is a pair of inherited pipes. No HTTP listener or file URL.
sealed class PanelHost : Form {
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr mode);
    [DllImport("user32.dll")] static extern bool ReleaseCapture();
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr hwnd, int msg, int w, int l);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int v, int size);
    [DllImport("dwmapi.dll")] static extern int DwmExtendFrameIntoClientArea(IntPtr hwnd, int[] margins);
    readonly WebView2 view = new WebView2();
    readonly string folder = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, ".."));
    Point anchor;
    bool requested;
    protected override bool ShowWithoutActivation { get { return true; } }
    readonly StreamWriter output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) {AutoFlush=true};
    bool ready, exiting;

    PanelHost(Point point) {
        anchor = point;
        Text = "MiniSkydive Liquid";
        FormBorderStyle = FormBorderStyle.None;
        AutoScaleMode = AutoScaleMode.None;
        ShowInTaskbar = false;
        TopMost = true;
        BackColor = Color.FromArgb(18,49,66);
        StartPosition = FormStartPosition.Manual;
        Bounds = new Rectangle(-24000,-24000,412,632);
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = Color.Transparent;
        view.AllowExternalDrop = false;
        Controls.Add(view);
    }

    void Place() {
        var area = Screen.FromPoint(anchor).WorkingArea;
        var scale = Math.Min(DeviceDpi / 96.0, Math.Min((area.Width-12)/412.0, (area.Height-12)/632.0));
        int w = (int)(412*scale), h = (int)(632*scale);
        int x = Math.Max(area.Left, Math.Min(area.Right,anchor.X)-w);
        int y = Math.Max(area.Top, Math.Min(area.Bottom,anchor.Y)-h);
        Bounds = new Rectangle(x,y,w,h);
        view.ZoomFactor = scale * 96 / DeviceDpi;
        int d = (int)(68*scale);
        using (var path = new GraphicsPath()) {
            path.AddArc(0,0,d,d,180,90);
            path.AddArc(w-d,0,d,d,270,90);
            path.AddArc(w-d,h-d,d,d,0,90);
            path.AddArc(0,h-d,d,d,90,90);
            path.CloseFigure();
            Region = new Region(path);
        }
        int kind = 3, dark = 1;
        DwmSetWindowAttribute(Handle, 20, ref dark, 4);
        if (DwmSetWindowAttribute(Handle, 38, ref kind, 4) == 0) {
            DwmExtendFrameIntoClientArea(Handle, new int[]{-1,-1,-1,-1});
            BackColor = Color.Black;
        }
        Show();
        Activate();
        view.Focus();
    }

    protected override async void OnShown(EventArgs args) {
        base.OnShown(args);
        try {
            string profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                          "MiniSkydive","PanelWebView");
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            await view.EnsureCoreWebView2Async(env);
            var web = view.CoreWebView2;
            var s = web.Settings;
            s.AreDevToolsEnabled = s.AreDefaultContextMenusEnabled = s.AreHostObjectsAllowed = false;
            s.IsStatusBarEnabled = s.IsZoomControlEnabled = s.AreBrowserAcceleratorKeysEnabled = false;
            s.IsPasswordAutosaveEnabled = s.IsGeneralAutofillEnabled = false;
            web.NewWindowRequested += (o,e)=>e.Handled=true;
            web.PermissionRequested += (o,e)=>e.State=CoreWebView2PermissionState.Deny;
            bool first=true;
            web.NavigationStarting += (o,e)=>{
                e.Cancel=!first || !e.Uri.StartsWith("data:text/html;", StringComparison.OrdinalIgnoreCase);
                first=false;
            };
            web.ProcessFailed += (o,e)=>{exiting=true; Close();};
            web.WebMessageReceived += (o,e)=>{
                if (e.Source!="about:blank") return;
                string json=e.WebMessageAsJson;
                if (json=="\"drag\"") {
                    ReleaseCapture();
                    SendMessage(Handle, 0x00A1, 2, 0);
                } else if (json=="\"painted\"") {
                    if (!requested) return;
                    Place();
                    output.WriteLine(json);
                } else if (json.Length < 131072) output.WriteLine(json);
            };
            web.NavigationCompleted += (o,e)=>{
                if(!e.IsSuccess || ready) { Console.Error.WriteLine(e.WebErrorStatus); Close(); return; }
                Hide();
                ready=true;
                output.WriteLine("\"loaded\"");
                var worker = new Thread(Read) {IsBackground=true};
                worker.Start();
            };
            string html = File.ReadAllText(Path.Combine(folder,"..","..","preview","liquid.html"));
            string css = File.ReadAllText(Path.Combine(folder,"desktop.css"));
            string js = File.ReadAllText(Path.Combine(folder,"desktop.js"));
            web.NavigateToString(html.Replace("</style>",css+"</style>").Replace("</script>", "\n"+js+"\n</script>"));
        } catch (Exception ex) {
            Console.Error.WriteLine(ex.GetType().Name + " " + ex.HResult);
            Close();
        }
    }

    void Read() {
        using (var reader = new StreamReader(Console.OpenStandardInput(), Encoding.UTF8)) {
            try {
                while (true) {
                    string line = reader.ReadLine();
                    if (line==null) break;
                    BeginInvoke((Action)(()=>{
                        if (line=="hide") {
                            requested=false;
                            Hide();
                            view.CoreWebView2.PostWebMessageAsJson("{\"park\":true}");
                        } else if (line.StartsWith("open ")) {
                            string[] parts=line.Split(' ');
                            anchor=new Point(int.Parse(parts[1]),int.Parse(parts[2]));
                            requested=true;
                        } else view.CoreWebView2.PostWebMessageAsJson(line);
                    }));
                }
                BeginInvoke((Action)(()=>{exiting=true; Close();}));
            } catch (InvalidOperationException) {}
        }
    }

    protected override void OnFormClosing(FormClosingEventArgs e) {
        if (!exiting && ready && e.CloseReason==CloseReason.UserClosing) {
            e.Cancel=true;
            view.CoreWebView2.PostWebMessageAsJson("{\"fold\":true}");
        }
        base.OnFormClosing(e);
    }

    [STAThread] static void Main(string[] args) {
        try {SetProcessDpiAwarenessContext(new IntPtr(-4));} catch (EntryPointNotFoundException) {}
        Application.EnableVisualStyles();
        Application.Run(new PanelHost(new Point(int.Parse(args[0]),int.Parse(args[1]))));
    }
}
