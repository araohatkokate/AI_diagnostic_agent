import { useState, useEffect, useRef } from "react";

export type LocationStatus = "idle" | "requesting" | "granted" | "denied";

export interface UserLocation {
  lat: number;
  lng: number;
  address: string;
  status: LocationStatus;
}

const NOMINATIM = "https://nominatim.openstreetmap.org/reverse";

async function reverseGeocode(lat: number, lng: number): Promise<string> {
  try {
    const res = await fetch(
      `${NOMINATIM}?lat=${lat}&lon=${lng}&format=json`,
      { headers: { "Accept-Language": "en" } }
    );
    const data = await res.json();
    // Try suburb or city, fall back to full display_name
    const a = data.address ?? {};
    return (
      [a.road, a.suburb || a.neighbourhood, a.city || a.town || a.village]
        .filter(Boolean)
        .join(", ") || data.display_name || `${lat.toFixed(4)}, ${lng.toFixed(4)}`
    );
  } catch {
    return `${lat.toFixed(4)}, ${lng.toFixed(4)}`;
  }
}

export function useLocation() {
  const [location, setLocation] = useState<UserLocation>({
    lat: 40.7128,
    lng: -74.0059,
    address: "",
    status: "idle",
  });

  const watchIdRef = useRef<number | null>(null);

  useEffect(() => {
    if (!navigator.geolocation) {
      setLocation((l) => ({ ...l, status: "denied" }));
      return;
    }

    setLocation((l) => ({ ...l, status: "requesting" }));

    const handleSuccess = async (pos: GeolocationPosition) => {
      const { latitude: lat, longitude: lng } = pos.coords;
      const address = await reverseGeocode(lat, lng);
      setLocation({ lat, lng, address, status: "granted" });
    };

    const handleError = () => {
      setLocation((l) => ({ ...l, status: "denied" }));
    };

    // Get initial position
    navigator.geolocation.getCurrentPosition(handleSuccess, handleError, {
      enableHighAccuracy: true,
      timeout: 10_000,
    });

    // Watch for updates
    watchIdRef.current = navigator.geolocation.watchPosition(
      handleSuccess,
      handleError,
      { enableHighAccuracy: true }
    );

    return () => {
      if (watchIdRef.current !== null) {
        navigator.geolocation.clearWatch(watchIdRef.current);
      }
    };
  }, []);

  /** Override with a manual address string → geocode via Nominatim */
  const setManualAddress = async (query: string) => {
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(query)}&format=json&limit=1`,
        { headers: { "Accept-Language": "en" } }
      );
      const results = await res.json();
      if (results.length > 0) {
        const { lat, lon, display_name } = results[0];
        setLocation({
          lat: parseFloat(lat),
          lng: parseFloat(lon),
          address: display_name,
          status: "granted",
        });
      }
    } catch {
      /* silently ignore geocoding errors */
    }
  };

  return { location, setManualAddress };
}
