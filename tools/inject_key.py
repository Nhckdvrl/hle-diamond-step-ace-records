import os, re, sys, tomllib
f = os.path.expanduser("<work>/private/penguin-home/projects/default_project/.project_config.toml")
env = dict(l.strip().split("=",1) for l in open(os.path.expanduser("~/.config/stepfun.env")) if "=" in l)
s = open(f).read()
if "api_key" not in s:
    s = s.replace("model_id = \"step-5\"\ncontext_window", "model_id = \"step-5\"\napi_key = \"%s\"\ncontext_window" % env["STEPFUN_API_KEY"], 1)
    open(f,"w").write(s)
d = tomllib.loads(s)
m = d["models"][0]
assert m["base_url"] == "https://api.stepfun.com/step_plan/v1" and m["api_key"] == env["STEPFUN_API_KEY"]
print("ok", m["provider"], m["model_id"], m["base_url"])
