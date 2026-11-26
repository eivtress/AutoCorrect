// AutoKorrektur.exe - liten oppstarter. Finner Python (runtime\pythonw.exe ved siden av, ellers
// pythonw.exe fra PATH) og den aktive programversjonen (current.txt -> app-x.y.z), og starter appen
// uten konsollvindu. Bygges av tools/package.py med csc.exe som følger med Windows (.NET Framework 4).
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("AutoKorrektur")]
[assembly: System.Reflection.AssemblyProduct("AutoKorrektur")]
[assembly: System.Reflection.AssemblyDescription("Retter skrivefeil mens du skriver")]
[assembly: System.Reflection.AssemblyVersion("3.1.0.0")]
[assembly: System.Reflection.AssemblyFileVersion("3.1.0.0")]

static class Launcher
{
    [STAThread]
    static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string python = Path.Combine(root, "runtime\\pythonw.exe");
        if (!File.Exists(python))
            python = "pythonw.exe";

        string app = root;
        string current = Path.Combine(root, "current.txt");
        if (File.Exists(current))
        {
            string name = File.ReadAllText(current).Trim();
            if (name.Length > 0 && Directory.Exists(Path.Combine(root, name)))
                app = Path.Combine(root, name);
        }

        string code = "import os,sys,runpy;sys.path.insert(0,os.environ['AUTOKORREKTUR_APP']);"
                    + "runpy.run_module('autokorrektur',run_name='__main__',alter_sys=True)";
        string extra = "";
        foreach (string a in args)
            extra += " \"" + a.Replace("\"", "") + "\"";

        ProcessStartInfo psi = new ProcessStartInfo(python, "-c \"" + code + "\"" + extra);
        psi.UseShellExecute = false;
        psi.WorkingDirectory = root;
        psi.EnvironmentVariables["AUTOKORREKTUR_APP"] = app;
        psi.EnvironmentVariables["AUTOKORREKTUR_HOME"] = root;
        try
        {
            Process.Start(psi);
            return 0;
        }
        catch (Exception e)
        {
            MessageBox.Show("Fant ikke Python for AutoKorrektur.\n\n" + python + "\n\n" + e.Message,
                            "AutoKorrektur", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return 1;
        }
    }
}
