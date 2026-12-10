
import { useEffect, useState } from "react";
import { getJson } from "../../services/api.js";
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

export default function ProviderProfilePage() {
  const { account } = useAuth();

  const [profile, setProfile] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!account?.id || account.role !== "provider") {
      setIsLoading(false);
      return;
    }

    let isCurrent = true;

    async function loadProfile() {
      setIsLoading(true);
      setError("");

      try {
        const data = await getJson(
          `/api/marketplace/providers/${account.id}`
        );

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

    loadProfile();

    return () => {
      isCurrent = false;
    };
  }, [account?.id, account?.role]);

  if (account?.role !== "provider") return null;

  if (isLoading) {
    return (
      <main className="provider-profile">
        <p role="status">Loading your profile...</p>
      </main>
    );
  }

  if (error) {
    return (
      <main className="provider-profile">
        <p className="provider-profile__error" role="alert">
          {error}
        </p>
      </main>
    );
  }

  if (!profile) return null;

  const initials = profile.name
    ? profile.name
        .split(" ")
        .filter(Boolean)
        .slice(0, 2)
        .map((part) => part[0].toUpperCase())
        .join("")
    : "P";

  return (
    <main className="provider-profile">
      <section className="provider-profile__heading">
        <p className="provider-profile__eyebrow">
          PROVIDER WORKSPACE
        </p>

        <h1>My Profile</h1>

        <p>View your account and professional information.</p>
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

          <div>
            <h2>{profile.name}</h2>
            <p>Service Provider</p>
          </div>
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

          <div className="provider-profile__field provider-profile__field--full">
            <span>About Me</span>
            <strong>
              {profile.bio || "No biography provided."}
            </strong>
          </div>

          <div className="provider-profile__field">
            <span>Member Since</span>
            <strong>{formatDate(profile.created_at)}</strong>
          </div>

          <div className="provider-profile__field">
            <span>Active Services</span>
            <strong>{profile.services?.length || 0}</strong>
          </div>
        </div>
      </section>
    </main>
  );
}
