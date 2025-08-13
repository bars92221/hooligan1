# generate_services.py
# Usage: python generate_services.py --max_topics_per_worker 500 --out_dir generated_services
import requests, math, os, json, argparse, shutil, zipfile, sys

BYBIT_REST = "https://api.bybit.com/v5/market/instruments-info"
INTERVALS = ["5","15","60","240","D"]  # topics per symbol

def fetch_usdt_linear():
    params = {"category":"linear"}
    r = requests.get(BYBIT_REST, params=params, timeout=15)
    r.raise_for_status()
    j = r.json()
    if j.get("retCode",0) != 0:
        raise RuntimeError("Bybit returned error: " + str(j))
    syms = []
    for item in j.get("result", []):
        symbol = item.get("symbol")
        status = item.get("status")
        if not symbol: continue
        if "USDT" in symbol and status == "Trading":
            syms.append(symbol)
    return sorted(list(set(syms)))

def chunk_list(lst, n):
    k, m = divmod(len(lst), n)
    return [ lst[i*k + min(i, m):(i+1)*k + min(i+1, m)] for i in range(n) ]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--max_topics_per_worker", type=int, default=500)
    p.add_argument("--out_dir", type=str, default="generated_services")
    p.add_argument("--template_dir", type=str, default="worker_template")
    args = p.parse_args()

    print("Fetching symbols from Bybit...")
    syms = fetch_usdt_linear()
    total = len(syms)
    if total == 0:
        print("No symbols fetched. Exiting.")
        return

    topics_per_symbol = len(INTERVALS)
    max_sym_per_worker = max(1, args.max_topics_per_worker // topics_per_symbol)
    workers = math.ceil(total / max_sym_per_worker)

    print(f"Total symbols: {total}, topics/symbol: {topics_per_symbol}")
    print(f"Max symbols/worker: {max_sym_per_worker} => Creating {workers} workers")

    # prepare out dir
    if os.path.exists(args.out_dir):
        shutil.rmtree(args.out_dir)
    os.makedirs(args.out_dir, exist_ok=True)

    chunks = chunk_list(syms, workers)
    for i, chunk in enumerate(chunks):
        svc = os.path.join(args.out_dir, f"service_{i}")
        shutil.copytree(args.template_dir, svc)
        with open(os.path.join(svc, "symbols.json"), "w") as f:
            json.dump(chunk, f, indent=2)
        # write a simple railway.json
        rail = {
            "build": {"builder": "python", "buildCommand": "pip install -r requirements.txt"},
            "deploy": {"startCommand": "python worker.py"},
            "name": f"macd-worker-{i}"
        }
        with open(os.path.join(svc, "railway.json"), "w") as f:
            json.dump(rail, f, indent=2)
        print(f"Wrote {svc} ({len(chunk)} symbols)")

    # zip bundle to out_dir and also to /tmp for Railway retrieval
    bundle = os.path.join(args.out_dir, "workers_bundle.zip")
    with zipfile.ZipFile(bundle, "w") as zf:
        for root, _, files in os.walk(args.out_dir):
            for file in files:
                if file == os.path.basename(bundle):
                    continue
                path = os.path.join(root, file)
                arc = os.path.relpath(path, args.out_dir)
                zf.write(path, arcname=arc)
    print("Bundle created at:", bundle)

    # also create a copy in /tmp so Railway users can download from the service filesystem
    try:
        tmp_bundle = "/tmp/workers_bundle.zip"
        shutil.copy2(bundle, tmp_bundle)
        print("Also copied bundle to", tmp_bundle)
        print("\nAfter deployment to Railway, retrieve the bundle by downloading /tmp/workers_bundle.zip from the project files.")
    except Exception as e:
        print("Couldn't copy to /tmp:", e)

if __name__ == '__main__':
    main()
