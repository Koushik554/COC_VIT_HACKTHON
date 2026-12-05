# Training on Kaggle from the command line

Kaggle account: GPU + internet need a **verified phone number** (kaggle.com/settings), otherwise the
run silently gets no GPU and no internet and fails at `pip install ultralytics`.

Setup (once): `pip install kaggle six`, then save your token from kaggle.com → Settings → API → Create New Token
in `%USERPROFILE%\.kaggle\` (never in the repo).

```powershell
# 1. upload the dataset (once; run from INSIDE the folder: the CLI breaks on Windows with "-p some/path")
mkdir ml\datasets\kaggle_upload; copy ml\kaggle\dataset-metadata.json ml\datasets\kaggle_upload\
move ml\datasets\warmind.zip ml\datasets\kaggle_upload\
cd ml\datasets\kaggle_upload; kaggle datasets create -p .

# 2. start training: copy the notebook next to kernel-metadata.json, then push from INSIDE ml\kaggle
copy ml\train_colab.ipynb ml\kaggle\
cd ml\kaggle; kaggle kernels push -p .
kaggle kernels status koushikbeekam/warmind-train      # QUEUED = waiting for a GPU, then RUNNING

# 3. when COMPLETE: get best.pt + metrics.json
kaggle kernels output koushikbeekam/warmind-train -p ..\..\ml\datasets\kaggle_out
```
Change `koushikbeekam` in both metadata files if another account trains.
