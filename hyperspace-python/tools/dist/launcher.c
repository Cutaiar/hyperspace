/* The executable of a distributed Mac app: it loads the Python carried in that
   app into its own process, so the process stays the bundle's. ROOT is that
   Python's folder, relative to the executable's; XOPTION marks which bundle
   this is (hyperspace.macapp). */
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    char raw[PATH_MAX], exe[PATH_MAX], joined[PATH_MAX], root[PATH_MAX], python[PATH_MAX];
    uint32_t size = sizeof raw;
    if (_NSGetExecutablePath(raw, &size) != 0 || realpath(raw, exe) == NULL)
        return 71;
    *strrchr(exe, '/') = '\0';
    snprintf(joined, sizeof joined, "%s/%s", exe, ROOT);
    if (realpath(joined, root) == NULL)
        return 71;
    snprintf(python, sizeof python, "%s/bin/python3", root);

    /* a child writes no bytecode into the signed bundle either, and no
       Python the Mac already has reaches in */
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    setenv("PYTHONNOUSERSITE", "1", 1);
    unsetenv("PYTHONHOME");
    unsetenv("PYTHONPATH");

    /* opened from Finder there is no command line: the app's start script */
    char *started[] = {argv[0], "-m", "hyperspace_boot", NULL};
    if (argc < 2) {
        argc = 3;
        argv = started;
    }

    PyConfig config;
    PyStatus status;
    PyConfig_InitPythonConfig(&config);
    config.write_bytecode = 0;
    config.user_site_directory = 0;
    status = PyConfig_SetBytesArgv(&config, argc, argv);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesString(&config, &config.home, root);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesString(&config, &config.program_name, python);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesString(&config, &config.executable, python);
    if (!PyStatus_Exception(status))
        status = PyWideStringList_Append(&config.xoptions, XOPTION);
    if (!PyStatus_Exception(status))
        status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status))
        Py_ExitStatusException(status);
    return Py_RunMain();
}
