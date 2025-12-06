import pandas as pd
import numpy as np
import os

# Set seed for reproducibility
np.random.seed(42)

# ========================
# Configuration Parameters
# ========================
DIRICHLET_ALPHA = 0.5  # Controls Non-IID degree. Lower (0.1) = High Non-IID; Higher (10.0) = IID.
PRIVACY_EPSILON = 1.0  # Privacy budget for Differential Privacy (FDP) simulation
POISON_RATIO = 0.3  # Percentage of labels to flip for the Byzantine Hospital

# ========================
# Step 1: Load Full Dataset
# ========================
print("Loading dataset...")
# Ensure 'patient_readings_updated_v7.csv.gz' (or v8) is in the same directory
# If using Colab, upload the file first.
try:
    df = pd.read_csv('patient_readings_updated_v8.csv.gz', compression='gzip')
except FileNotFoundError:
    # Fallback for testing if file not found, create dummy data
    print("Warning: Dataset not found. Creating dummy data for demonstration...")
    df = pd.DataFrame({
        'patient_id': np.repeat(np.arange(100), 50),
        'status': np.random.choice([0, 1, 2, 3, 4], 5000),
        'feature1': np.random.rand(5000),
        'feature2': np.random.rand(5000)
    })

df['status'] = df['status'].astype(int)
patients = df['patient_id'].unique()
n_patients = len(patients)
print(f"Total patients: {n_patients}")

# ========================
# Step 2: Dirichlet Partitioning (Quantifiable Non-IID)
# ========================
print(f"\nPartitioning data using Dirichlet Distribution (Alpha={DIRICHLET_ALPHA})...")

# Get unique labels (statuses)
unique_classes = np.sort(df['status'].unique())
n_classes = len(unique_classes)

# Map each patient to their majority status (simplification for patient-level splitting)
patient_labels = []
for pid in patients:
    # Assign patient label based on the most frequent status in their readings
    mode_status = df[df['patient_id'] == pid]['status'].mode()[0]
    patient_labels.append(mode_status)
patient_labels = np.array(patient_labels)

# Create indices for each class
class_indices = [np.where(patient_labels == c)[0] for c in unique_classes]

# 3 Hospitals
n_clients = 3
hospital_indices = [[] for _ in range(n_clients)]

# Distribute patients of each class using Dirichlet
for c, indices in zip(unique_classes, class_indices):
    np.random.shuffle(indices)
    # Sample proportions from Dirichlet distribution
    proportions = np.random.dirichlet(np.repeat(DIRICHLET_ALPHA, n_clients))

    # Balance check: ensure no hospital gets 0 patients if possible
    proportions = np.array([p * (len(indices) < n_clients or p > 0.05) for p in proportions])
    proportions = proportions / proportions.sum()

    # Calculate split points
    split_indices = (np.cumsum(proportions) * len(indices)).astype(int)[:-1]

    # Split the indices for this class among hospitals
    hospital_splits = np.split(indices, split_indices)

    for i in range(n_clients):
        hospital_indices[i].extend(hospital_splits[i])

# Convert indices back to patient IDs
hosp_patients = [patients[idx_list] for idx_list in hospital_indices]

print(f"Hospital A Patients: {len(hosp_patients[0])}")
print(f"Hospital B Patients: {len(hosp_patients[1])}")
print(f"Hospital C Patients: {len(hosp_patients[2])}")


# ========================
# Step 3: Create Hospital Dataframes & Add Noise (FDP)
# ========================
def add_dp_noise(dataframe, epsilon):
    """
    Adds Laplacian noise to numerical features to simulate Local Differential Privacy.
    In a real FL system, this noise is added to gradients/updates.
    Here, we add it to data to simulate 'noisy' local views for the experiment.
    """
    numeric_cols = dataframe.select_dtypes(include=[np.number]).columns.tolist()
    numeric_cols = [c for c in numeric_cols if c not in ['patient_id', 'status', 'timestamp']]  # Exclude IDs/Labels

    noisy_df = dataframe.copy()

    # Sensitivity is estimated (e.g., range of vitals).
    # For normalized data (0-1), sensitivity is 1.
    sensitivity = 1.0
    scale = sensitivity / epsilon

    noise = np.random.laplace(0, scale, noisy_df[numeric_cols].shape)
    noisy_df[numeric_cols] += noise

    return noisy_df


hosp_dfs = []
hospital_names = ['Hospital_A', 'Hospital_B', 'Hospital_C']

for i, pids in enumerate(hosp_patients):
    # Create base dataframe
    local_df = df[df['patient_id'].isin(pids)].copy()

    # Apply Differential Privacy Noise (Simulating FDP)
    # Note: We apply this to ALL hospitals to simulate a privacy-preserving network.
    # For ablation, you can run this script with different EPSILON values.
    local_df_noisy = add_dp_noise(local_df, PRIVACY_EPSILON)

    hosp_dfs.append(local_df_noisy)

# ========================
# Step 4: Create Byzantine (Poisoned) Dataset for Hospital C
# ========================
# To test Robust Aggregation, we create a 'Poisoned' version of Hospital C
# Strategy: Label Flipping (e.g., Critical -> Normal)
print(f"\nCreating Byzantine Poisoned Data for Hospital C (Poison Ratio: {POISON_RATIO})...")

hosp_c_poisoned = hosp_dfs[2].copy()
mask = np.random.rand(len(hosp_c_poisoned)) < POISON_RATIO


# Flip Strategy:
# Status 3 (Critical) -> Status 0 (Normal) [Dangerous!]
# Status 0 (Normal) -> Status 3 (Critical) [False Alarm]
def flip_label(label):
    if label == 3: return 0
    if label == 0: return 3
    return label  # Keep others for now or flip randomly


hosp_c_poisoned.loc[mask, 'status'] = hosp_c_poisoned.loc[mask, 'status'].apply(flip_label)


# ========================
# Step 5: Verify Distributions & Save
# ========================
def print_distribution(name, dataframe):
    dist = dataframe['status'].value_counts(normalize=True).sort_index()
    print(f"\n{name} Label Distribution:")
    for status, pct in dist.items():
        print(f"  Status {int(status)}: {pct:.2%}")


for name, dataframe in zip(hospital_names, hosp_dfs):
    print_distribution(name, dataframe)

print_distribution("Hospital C (Poisoned)", hosp_c_poisoned)

# Save Files
hosp_dfs[0].to_csv('hospital_A_dirichlet.csv.gz', index=False, compression='gzip')
hosp_dfs[1].to_csv('hospital_B_dirichlet.csv.gz', index=False, compression='gzip')
hosp_dfs[2].to_csv('hospital_C_dirichlet.csv.gz', index=False, compression='gzip')
hosp_c_poisoned.to_csv('hospital_C_poisoned.csv.gz', index=False, compression='gzip')

print("\n✅ Datasets Generated:")
print(f"  1. hospital_A_dirichlet.csv.gz (Alpha={DIRICHLET_ALPHA}, Epsilon={PRIVACY_EPSILON})")
print(f"  2. hospital_B_dirichlet.csv.gz (Alpha={DIRICHLET_ALPHA}, Epsilon={PRIVACY_EPSILON})")
print(f"  3. hospital_C_dirichlet.csv.gz (Alpha={DIRICHLET_ALPHA}, Epsilon={PRIVACY_EPSILON})")
print(f"  4. hospital_C_poisoned.csv.gz  (For Robustness Testing)")