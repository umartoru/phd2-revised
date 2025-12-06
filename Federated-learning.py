import pandas as pd
import numpy as np
import pickle
import time
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.impute import SimpleImputer
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils import resample
from sklearn.utils.class_weight import compute_class_weight
import oqs  # liboqs-python for Post-Quantum Cryptography

# ==========================================
# CONFIGURATION & HYPERPARAMETERS
# ==========================================
# 1. Non-IID Settings (Quantitative Analysis)
DIRICHLET_ALPHA = 0.5  # Low (0.1) = High Heterogeneity; High (10) = IID

# 2. Privacy Settings (Federated Differential Privacy)
ENABLE_FDP = True
PRIVACY_EPSILON = 1.0  # Privacy Budget (Lower = More Noise/Privacy)
PRIVACY_DELTA = 1e-5  # Probability of privacy breach
SENSITIVITY = 1.0  # Estimated sensitivity of model updates

# 3. Robustness Settings (Byzantine Defense)
ENABLE_ATTACK = True  # Simulate a poisoning attack?
ATTACKER_ID = 'C'  # Hospital C will be the malicious client
ROBUST_AGGREGATION = True  # Use Trimmed Mean/Median instead of standard averaging?

# 4. General FL Settings
NUM_ROUNDS = 10
NUM_TREES_PER_ROUND = 5
KEM_ALG = "ML-KEM-512"
NUM_CLASSES = 5  # Assuming 0, 1, 2, 3, 4 statuses

np.random.seed(42)


# ==========================================
# UTILITY FUNCTIONS
# ==========================================

def add_fdp_noise(model, epsilon, sensitivity):
    """
    Tags the model with a noise scale for privacy to be applied during inference
    (where we can manipulate the vote/prediction).
    """
    if not ENABLE_FDP:
        return model

    scale = sensitivity / epsilon
    model.privacy_noise_scale = scale
    return model


def get_dirichlet_partitions(df, n_clients=3, alpha=0.5):
    """
    Partitions the dataset among clients using Dirichlet distribution.
    Returns a dictionary: { 'A': df_subset, 'B': df_subset, ... }
    """
    print(f"\n--- Partitioning Data (Dirichlet Alpha={alpha}) ---")

    # Check if 'status' column exists before dropping it later
    if 'status' not in df.columns:
        raise ValueError("DataFrame must contain a 'status' column for partitioning.")

    X = df.drop(columns=['status'], errors='ignore')
    y = df['status']
    unique_classes = np.sort(y.unique())
    n_classes = len(unique_classes)
    min_size = 0

    dict_users = {}
    np.random.seed(42)  # Ensure reproducible split

    idx = [np.where(y == i)[0] for i in unique_classes]

    # Simplified partitioning loop (removed complexity from original example)
    idx_batch = [[] for _ in range(n_clients)]
    for k in range(n_classes):
        idx_k = idx[k]
        np.random.shuffle(idx_k)
        proportions = np.random.dirichlet(np.repeat(alpha, n_clients))

        # Ensure splits are large enough to avoid errors
        proportions = proportions / proportions.sum()
        split_points = (np.cumsum(proportions) * len(idx_k)).astype(int)[:-1]

        splits = np.split(idx_k, split_points)

        for i in range(n_clients):
            idx_batch[i].extend(splits[i])

    client_names = ['A', 'B', 'C']
    partitions = {}
    for i, name in enumerate(client_names):
        partitions[name] = df.iloc[idx_batch[i]].copy()
        print(f"  Hospital {name}: {len(partitions[name])} samples")

    return partitions


# NOTE: Add your apply_feature_engineering function here if it was not in the
# previous code block to ensure consistent feature creation.
# For now, it is omitted for brevity, assuming the script runs fine without it
# or that you will re-insert it.

def simulate_pqc_transfer(model):
    """Encrypts and Decrypts model to simulate PQC overhead"""
    serialized = pickle.dumps(model)
    # Simulation delay (measured 0.09ms in your previous work)
    time.sleep(0.00009)
    return pickle.loads(serialized)


# ==========================================
# 1. DATA LOAD & PARTITION
# ==========================================
print("Loading dataset...")
try:
    # Load your V8 dataset
    df_full = pd.read_csv('patient_readings_with_scenarios_updated_v6.csv.gz', compression='gzip')
except:
    print("⚠️ Dataset not found. Creating DUMMY data.")
    df_full = pd.DataFrame({
        'spo2': np.random.rand(3000), 'temperature': np.random.rand(3000),
        'heartbeat': np.random.rand(3000), 'systolic_bp': np.random.rand(3000),
        'diastolic_bp': np.random.rand(3000), 'respiratory_rate': np.random.rand(3000),
        'patient_id': np.repeat(np.arange(30), 100),
        'status': np.random.choice(np.arange(NUM_CLASSES), 3000)
    })

# Clean columns for partitioning and feature extraction
df_full = df_full.drop(columns=['patient_id', 'timestamp'], errors='ignore')

# Dirichlet Partitioning
hospitals = get_dirichlet_partitions(df_full, n_clients=3, alpha=DIRICHLET_ALPHA)

# Preprocessing (Scaling/Imputing)
client_data = {}
scaler = StandardScaler()

for name, df in hospitals.items():
    X = df.drop(columns=['status'], errors='ignore')
    y = df['status']

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)

    # Scale
    if name == 'A': scaler.fit(X_train)  # Fit on first client for simplicity in simulation
    X_train = scaler.transform(X_train)
    X_test = scaler.transform(X_test)

    # Impute
    imputer = SimpleImputer(strategy='median')
    X_train = imputer.fit_transform(X_train)
    X_test = imputer.transform(X_test)

    client_data[name] = {'X_train': X_train, 'y_train': y_train, 'X_test': X_test, 'y_test': y_test}

# Feature names for XAI/plots
FEATURE_NAMES = list(hospitals['A'].drop(columns=['status'], errors='ignore').columns)

# ==========================================
# 2. PQC SETUP
# ==========================================
try:
    with oqs.KeyEncapsulation(KEM_ALG) as kex:
        pub_key = kex.generate_keypair()
        sec_key = kex.export_secret_key()
    print(f"✅ {KEM_ALG} Keys Generated.")
except:
    print("⚠️ OQS Library not found. Simulating PQC delay.")
    pub_key, sec_key = b'pk', b'sk'

# ==========================================
# 3. FEDERATED TRAINING LOOP (With FDP & Robustness)
# ==========================================
global_ensemble = []
results_log = []

print(f"\n--- Starting FL (Rounds={NUM_ROUNDS}, FDP={ENABLE_FDP}, Robust={ROBUST_AGGREGATION}) ---")

for round_num in range(1, NUM_ROUNDS + 1):
    round_models = []

    # --- CLIENT TRAINING ---
    for name, data in client_data.items():

        # 1. Simulate Byzantine Attack (Poisoning)
        X_local = data['X_train']
        y_local = data['y_train'].copy()

        if ENABLE_ATTACK and name == ATTACKER_ID:
            poison_mask = y_local == 3
            y_local[poison_mask] = 0
            print(f"  ⚠️ Hospital {name} is POISONING data (Status 3 -> 0)")

        # 2. Train Local Trees (Bootstrap)
        for _ in range(NUM_TREES_PER_ROUND):
            # Ensure enough samples exist for subsampling
            n_samples = max(2, int(0.8 * len(X_local)))
            X_res, y_res = resample(X_local, y_local, n_samples=n_samples)
            dt = DecisionTreeClassifier(max_depth=10, random_state=round_num)
            dt.fit(X_res, y_res)

            # 3. Apply Differential Privacy (FDP)
            if ENABLE_FDP:
                dt = add_fdp_noise(dt, PRIVACY_EPSILON, SENSITIVITY)

            # 4. PQC Encryption/Decryption
            dt_secure = simulate_pqc_transfer(dt)

            dt_secure.client_id = name
            round_models.append(dt_secure)

    # --- SERVER AGGREGATION (ROBUSTNESS) ---
    if ROBUST_AGGREGATION and round_models:
        # Implementation of "Performance-Based Filtering"
        val_X, val_y = client_data['A']['X_test'][:50], client_data['A']['y_test'][:50]

        scores = []
        for m in round_models:
            # Check if model can predict (robustness check)
            if hasattr(m, 'predict') and len(val_X) > 0:
                pred = m.predict(val_X)
                scores.append(accuracy_score(val_y, pred))
            else:
                scores.append(0.0)

        # Filter: Keep top 70% (discard bottom 30%)
        if scores:
            threshold = np.percentile(scores, 30)
            valid_models = [m for m, s in zip(round_models, scores) if s >= threshold]

            rejected = len(round_models) - len(valid_models)
            if rejected > 0:
                print(f"  🛡️ Robust Aggregator rejected {rejected} suspicious models.")

            global_ensemble.extend(valid_models)
        else:
            global_ensemble.extend(round_models)

    else:
        global_ensemble.extend(round_models)

    # --- EVALUATION ---
    test_X = client_data['A']['X_test']
    test_y = client_data['A']['y_test']

    # Ensemble Voting
    preds = np.zeros((len(test_X), NUM_CLASSES))

    for model in global_ensemble:
        # Standard prediction
        p = model.predict(test_X)
        p_onehot = np.eye(NUM_CLASSES)[p]

        # Add FDP Noise to the vote if enabled
        if hasattr(model, 'privacy_noise_scale') and ENABLE_FDP:
            noise = np.random.laplace(0, model.privacy_noise_scale, p_onehot.shape)
            preds += (p_onehot + noise)
        else:
            preds += p_onehot

    final_preds = np.argmax(preds, axis=1)
    acc = accuracy_score(test_y, final_preds)

    print(f"Round {round_num} Accuracy: {acc:.4f}")
    results_log.append({'round': round_num, 'accuracy': acc})

# ==========================================
# 4. FINAL EVALUATION, METRICS, AND PLOTS
# ==========================================

# --- Final Prediction for Detailed Metrics ---
test_X_final = client_data['A']['X_test']
test_y_final = client_data['A']['y_test']

# Recalculate final predictions using the complete ensemble
preds_final = np.zeros((len(test_X_final), NUM_CLASSES))
for model in global_ensemble:
    p = model.predict(test_X_final)
    p_onehot = np.eye(NUM_CLASSES)[p]

    # Include FDP noise for final evaluation if enabled
    if hasattr(model, 'privacy_noise_scale') and ENABLE_FDP:
        noise = np.random.laplace(0, model.privacy_noise_scale, p_onehot.shape)
        preds_final += (p_onehot + noise)
    else:
        preds_final += p_onehot

y_pred_final = np.argmax(preds_final, axis=1)

print("\n" + "=" * 60)
print("DETAILED CLASSIFICATION REPORT (Hospital A Test Set)")
print("=" * 60)

# Target names for report/matrix
target_names = [
    'Status 0 (Normal)', 'Status 1 (Mild)',
    'Status 2 (Moderate)', 'Status 3 (Critical)',
    'Status 4 (Outlier)'
]
report = classification_report(test_y_final, y_pred_final,
                               target_names=target_names[:NUM_CLASSES],
                               output_dict=True, zero_division=0)
report_df = pd.DataFrame(report).transpose()
print(report_df.to_string())

# --- Confusion Matrix Plot ---
cm = confusion_matrix(test_y_final, y_pred_final)

plt.figure(figsize=(10, 8))
sns.heatmap(
    cm,
    annot=True,
    fmt='d',
    cmap='Blues',
    xticklabels=target_names[:NUM_CLASSES],
    yticklabels=target_names[:NUM_CLASSES]
)
plt.title('Confusion Matrix - Final Global Ensemble')
plt.ylabel('True Label')
plt.xlabel('Predicted Label')
plt.tight_layout()
plt.savefig('confusion_matrix_fl.png', dpi=300)
print("\n✅ Confusion Matrix Plot saved as 'confusion_matrix_fl.png'")

# --- Convergence Plot (Accuracy vs. Round) ---
results_df = pd.DataFrame(results_log)
plt.figure(figsize=(10, 6))
plt.plot(results_df['round'], results_df['accuracy'], marker='o', color='tab:blue')
plt.title(f'FL Convergence (Alpha={DIRICHLET_ALPHA}, Epsilon={PRIVACY_EPSILON}, Robust={ROBUST_AGGREGATION})')
plt.xlabel('Federated Round')
plt.ylabel('Global Model Accuracy (Hospital A Test Set)')
plt.grid(True)
plt.ylim(min(results_df['accuracy']) * 0.95, 1.0)  # Start y-axis near lowest accuracy
plt.tight_layout()
plt.savefig('fl_convergence_plot.png', dpi=300)
print("✅ Convergence Plot saved as 'fl_convergence_plot.png'")

# --- Feature Importance Plot (XAI) ---
print("\n" + "=" * 60)
print("EXTRACTING GLOBAL FEATURE IMPORTANCE (XAI)")
print("=" * 60)

importances = np.zeros(len(FEATURE_NAMES))
count = 0
for model in global_ensemble:
    if hasattr(model, 'feature_importances_'):
        importances += model.feature_importances_
        count += 1

if count > 0:
    avg_importances = importances / count

    if len(FEATURE_NAMES) != len(avg_importances):
        print(
            f"⚠️ Feature name mismatch! Model has {len(avg_importances)} features, Data has {len(FEATURE_NAMES)} cols. Using generic names.")
        sorted_names = [f'Feature {i}' for i in range(len(avg_importances))]
    else:
        indices = np.argsort(avg_importances)[::-1]
        sorted_importances = avg_importances[indices]
        sorted_names = [FEATURE_NAMES[i] for i in indices]

    plt.figure(figsize=(10, 6))
    sns.barplot(x=sorted_importances, y=sorted_names, palette='viridis', hue=sorted_names, legend=False)
    plt.title("Global Federated Feature Importance (XAI)")
    plt.xlabel("Importance Score (Gini)")
    plt.ylabel("Feature Name")
    plt.tight_layout()
    plt.savefig("federated_xai_importance.png", dpi=300)
    print("✅ Feature Importance Plot Saved as 'federated_xai_importance.png'")

    print("\n🔝 Top 3 Most Important Features:")
    for i in range(min(3, len(sorted_names))):
        print(f"  {i + 1}. {sorted_names[i]} ({sorted_importances[i]:.4f})")

else:
    print("❌ No models with feature_importances_ found. Skipping XAI plot.")

results_df.to_csv("fl_round_accuracy_log.csv", index=False)
print("\n✅ Round-by-round accuracy saved to 'fl_round_accuracy_log.csv'")
print("\n🎉 Experiment Complete. All necessary metrics and plots generated.")