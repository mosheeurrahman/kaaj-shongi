import LocationField from "../../components/discovery/LocationField.jsx";
import { getCustomerProfile, updateCustomerProfile } from "../../services/locationService.js";
import { notifyProfileChange } from "../../services/sessionStore.js";
import { useMatch, useNavigate, useOutletContext } from "react-router-dom";
import { useEffect, useState } from "react";
import { getDiscoveryLocation, getProviderProfile } from "../../services/marketplaceService.js";
import { updateProviderProfile, uploadProfilePicture } from "../../services/providerService.js";
import { useDiscoveryLocation } from "../../hooks/useDiscoveryLocation.js";
import { useAuth } from "../../hooks/useAuth.js";
import "./ProviderProfilePage.css";

function formatDate(dateValue) {
  if (!dateValue) return "Not available";

  const date = new Date(dateValue);

  if (Number.isNaN(date.getTime())) return "Not available";

  return date.toLocaleDateString("en-BD", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

async function loadProvider(id) {
  const [profile, location] = await Promise.all([getProviderProfile(id), getDiscoveryLocation()]);
  return { ...profile, ...location };
}

function formValues(data) {
  return {
    name: data.name || "",
    email: data.email || "",
    phone_no: data.phone_no || "",
    address: data.address || "",
    latitude: data.latitude,
    longitude: data.longitude,
    bio: data.bio || "",
  };
}

export default function MemberProfilePage() {
  const { account, profileRevision } = useAuth();
  const discovery = useDiscoveryLocation();
  const customer = account.role === "customer";
  const navigate = useNavigate();
  const editingCustomer = useMatch("/customer/profile/edit");
  const [profile, setProfile] = useState(null);
  const [edits, setEdits] = useState({});
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [editingProvider, setEditingProvider] = useState(false);
  const isEditing = customer ? Boolean(editingCustomer) : editingProvider;

  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const updateIdentity = useOutletContext();
  useEffect(() => {
    if (profile && !customer) updateIdentity(profile);
  }, [profile, updateIdentity, customer]);

  useEffect(() => {
    let isCurrent = true;

    async function fetchProfile() {
      try {
        const data = customer ? await getCustomerProfile() : await loadProvider(account.id);

        if (isCurrent) {
          setProfile(data);
        }
      } catch (err) {
        if (isCurrent) {
          setError(err.message || "Unable to load your profile.");
        }
      } finally {
        if (isCurrent) {
          setIsLoading(false);
        }
      }
    }

    fetchProfile();

    return () => {
      isCurrent = false;
    };
  }, [account.id, customer, profileRevision]);

  if (isLoading) {
    return (
      <main className="provider-profile">
        <p role="status">Loading your profile...</p>
      </main>
    );
  }

  if (error && !profile) {
    return (
      <main className="provider-profile">
        <p className="provider-profile__error" role="alert">
          {error}
        </p>
      </main>
    );
  }

  if (!profile) return null;

  const form = { ...formValues(profile), ...edits };

  function setIsEditing(next) {
    if (customer) navigate(next ? "/customer/profile/edit" : "/customer/profile", { replace: !next });
    else setEditingProvider(next);
  }

  const initials = profile.name
    ? profile.name
        .split(" ")
        .filter(Boolean)
        .slice(0, 2)
        .map((part) => part[0].toUpperCase())
        .join("")
    : "P";

  function handleChange(event) {
    const { name, value } = event.target;

    setEdits((previous) => ({
      ...previous,
      [name]: value,
    }));
  }

  function handleCancel() {
    setEdits({});
    setIsEditing(false);
    setError("");
    setSuccess("");
  }

  async function handleSave(event) {
    event.preventDefault();

    setError("");
    setSuccess("");
    setIsSaving(true);

    try {
      const changes = {
        name: form.name.trim(),
        phone_no: form.phone_no.trim() || null,
        ...form.selectedLocation,
      };
      const updated = customer ? await updateCustomerProfile(changes) : await updateProviderProfile({
        ...changes, email: form.email.trim(), bio: form.bio.trim() || null,
      });
      setProfile((previous) => ({ ...previous, ...updated, profile_pic_path: previous.profile_pic_path }));
      setEdits({});
      if (customer) {
        if (form.selectedLocation) discovery.updateSavedLocation(form.selectedLocation);
        notifyProfileChange();
      }
      setIsEditing(false);
      setSuccess("Profile updated successfully.");
    } catch (err) {
      setError(err.message || "Unable to update your profile.");
    } finally {
      setIsSaving(false);
    }
  }

  async function handlePictureChange(event) {
    const file = event.target.files?.[0];

    if (!file) return;

    setError("");
    setSuccess("");

    const allowedTypes = [
      "image/jpeg",
      "image/png",
      "image/webp",
    ];

    if (!allowedTypes.includes(file.type)) {
      setError("Choose a JPEG, PNG or WebP image.");
      event.target.value = "";
      return;
    }

    if (file.size > 5 * 1024 * 1024) {
      setError("Profile picture must be 5 MB or smaller.");
      event.target.value = "";
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    setIsUploading(true);

    try {
      const result = await uploadProfilePicture(formData);

      setProfile((previous) => ({
        ...previous,
        profile_pic_path: result.profile_pic_path,
      }));

      setSuccess("Profile picture updated successfully.");
    } catch (err) {
      setError(err.message || "Unable to upload profile picture.");
    } finally {
      setIsUploading(false);
      event.target.value = "";
    }
  }

  return (
    <main className="provider-profile">
      <section className="provider-profile__heading">
        <p className="provider-profile__eyebrow">
          {customer ? "CUSTOMER" : "PROVIDER"} WORKSPACE
        </p>

        <h1>My Profile</h1>

        <p>View and manage your account information.</p>
      </section>

      <section className="provider-profile__card">
        <div className="provider-profile__identity">
          {profile.profile_pic_path?.startsWith("https://") ||
          profile.profile_pic_path?.startsWith("http://") ? (
            <img
              className="provider-profile__avatar"
              src={profile.profile_pic_path}
              alt={`${profile.name} profile`}
            />
          ) : (
            <div className="provider-profile__avatar provider-profile__avatar--placeholder">
              {initials}
            </div>
          )}

          <div className="provider-profile__identity-info">
            <h2>{profile.name}</h2>
            <p>{customer ? "Customer" : "Service Provider"}</p>

            {!customer && <label className="provider-profile__picture-button">
              {isUploading ? "Uploading..." : "Change Profile Picture"}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handlePictureChange}
                disabled={isUploading}
              />
            </label>}
          </div>
        </div>

        {error && (
          <p className="provider-profile__error" role="alert">
            {error}
          </p>
        )}

        {success && (
          <p className="provider-profile__success" role="status">
            {success}
          </p>
        )}

        {isEditing ? (
          <form
            className="provider-profile__form"
            onSubmit={handleSave}
          >
            <div className="provider-profile__form-grid">
              <label className="provider-profile__input-group">
                Full Name
                <input
                  name="name"
                  type="text"
                  value={form.name}
                  onChange={handleChange}
                  maxLength={100}
                  required
                />
              </label>

              <label className="provider-profile__input-group">
                Email Address
                <input
                  name="email"
                  type="email"
                  readOnly={customer}
                  value={form.email}
                  onChange={handleChange}
                  required
                />
              </label>

              <label className="provider-profile__input-group">
                Phone Number
                <input
                  name="phone_no"
                  type="tel"
                  value={form.phone_no}
                  onChange={handleChange}
                  maxLength={25}
                />
              </label>

              <div className="provider-profile__input-group provider-profile__input-group--full">
                Address
                <LocationField value={form.selectedLocation ?? form} disabled={isSaving} business={!customer}
                  onChange={(point) => setEdits((current) => ({ ...current, selectedLocation: point }))} />
              </div>

              {!customer && <label className="provider-profile__input-group provider-profile__input-group--full">
                About Me
                <textarea
                  name="bio"
                  value={form.bio}
                  onChange={handleChange}
                  maxLength={2000}
                  rows={5}
                />
              </label>}
            </div>

            <div className="provider-profile__actions">
              <button
                type="button"
                className="provider-profile__cancel-button"
                onClick={handleCancel}
                disabled={isSaving}
              >
                Cancel
              </button>

              <button
                type="submit"
                className="provider-profile__save-button"
                disabled={isSaving}
              >
                {isSaving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </form>
        ) : (
          <>
            <div className="provider-profile__actions provider-profile__view-actions">
              <button
                type="button"
                className="provider-profile__save-button"
                onClick={() => {
                  setError("");
                  setSuccess("");
                  setEdits({});
                  setIsEditing(true);
                }}
              >
                Edit Profile
              </button>
            </div>

            <div className="provider-profile__details">
              <div className="provider-profile__field">
                <span>Full Name</span>
                <strong>{profile.name || "Not provided"}</strong>
              </div>

              <div className="provider-profile__field">
                <span>Email Address</span>
                <strong>{profile.email || "Not provided"}</strong>
              </div>

              <div className="provider-profile__field">
                <span>Phone Number</span>
                <strong>{profile.phone_no || "Not provided"}</strong>
              </div>

              <div className="provider-profile__field">
                <span>Address</span>
                <strong>{profile.address || "Not provided"}</strong>
              </div>

              {!customer && <div className="provider-profile__field provider-profile__field--full">
                <span>About Me</span>
                <strong>
                  {profile.bio || "No biography provided."}
                </strong>
              </div>}

              <div className="provider-profile__field">
                <span>Member Since</span>
                <strong>{formatDate(profile.created_at)}</strong>
              </div>

              {!customer && <div className="provider-profile__field">
                <span>Active Services</span>
                <strong>{profile.services?.length || 0}</strong>
              </div>}
            </div>
          </>
        )}
      </section>
    </main>
  );
}
