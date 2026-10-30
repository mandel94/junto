"""
Worker LightGBM: addestra e predice in un processo separato.

Va eseguito come script (lo lancia ranking/lgbm_client.py con sys.executable).
lightgbm DEVE essere importato per primo: su Windows, se pandas viene caricato prima,
training e predizione crashano (due runtime C++ diversi nello stesso processo).
Per questo questo file non importa pandas e il processo genitore non importa lightgbm.

Protocollo: argv = [modo, percorso_input.pkl, percorso_output.pkl]. Il risultato va in un
file e non su stdout, perché le librerie native possono stampare su stdout.
"""
import lightgbm as lgb  # deve restare la prima importazione
import pickle
import sys


def _train(request: dict) -> dict:
    model = lgb.LGBMRegressor(**request["params"])
    model.fit(request["X_train"], request["y_train"])
    return {"blob": pickle.dumps(model), "preds_val": model.predict(request["X_val"])}


def _predict(request: dict) -> dict:
    model = pickle.loads(request["blob"])
    return {"preds": model.predict(request["X"])}


MODES = {"train": _train, "predict": _predict}


if __name__ == "__main__":
    mode, in_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    with open(in_path, "rb") as f:
        request = pickle.load(f)
    result = MODES[mode](request)
    with open(out_path, "wb") as f:
        pickle.dump(result, f)
