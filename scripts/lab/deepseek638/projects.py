"""Create isolated, versioned Python tasks without a prefilled solution."""
import json
from pathlib import Path
import subprocess
import sys

TASKS = {
    "slug": (
        "Build a release slug from all command line arguments. Join the words with a single hyphen, "
        "lowercase the result, and print it. Split on any whitespace, including whitespace within arguments. "
        "Keep digits and punctuation. No arguments prints a blank line.",
        [(["New", "Release"], "new-release"), (["  x   y "], "x-y"), (["v2.0"], "v2.0"),
         (["A", "  B C"], "a-b-c"), ([], "")],
        [([" Beta   1.2 ", " ", "rc"], "beta-1.2-rc"), (["USB_C"], "usb_c"), (["One\tTwo"], "one-two"),
         (["", "A+B!"], "a+b!")]),
    "manifest": (
        "Build a package manifest. Print unique command line arguments in order of first appearance, "
        "separated by a single comma. Preserve case and spaces within each item. No arguments prints a blank line.",
        [(["b","a","b"], "b,a"), (["x"], "x"), (["a","A"], "a,A"), (["file name","bin"], "file name,bin"), ([], "")],
        [(["lib","test","lib","src","test"], "lib,test,src"), (["Z","Z","z"], "Z,z"),
         (["lib test","doc","lib test"], "lib test,doc"), (["a"]*15, "a")]),
}


def create(name, folder):
    task, cases, independent = TASKS[name]
    folder.mkdir(parents=True)
    spec = dict(kind="argv", target=name+".py", task=task,
                examples=[dict(args=a, output=b, exit=0) for a,b in cases])
    (folder/"contract.json").write_text(json.dumps(spec, indent=2)+"\n")
    (folder/"test_project.py").write_text(f'''from pathlib import Path
import sys
import subprocess


def test_independent():
    file = Path(__file__).with_name("{name}.py")
    for args, output in {independent!r}:
        r = subprocess.run([sys.executable, "-I", "-B", str(file), *args], text=True,
                           timeout=4, capture_output=True)
        assert (r.returncode, r.stdout, r.stderr) == (0, output+"\\n", "")
''')
    for command in (["init","-q"], ["add","contract.json","test_project.py"],
                    ["-c","user.name=MODAI Lab","-c","user.email=lab@example.invalid",
                     "commit","-qm","Record the acceptance contract and independent checks"]):
        subprocess.run(["git",*command],cwd=folder,check=True)


if __name__ == "__main__":
    for project in TASKS:
        create(project, Path(sys.argv[1]).resolve()/project)
