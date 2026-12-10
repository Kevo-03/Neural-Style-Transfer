"use client";

import React, { createContext, useCallback, useContext, useState } from "react";

interface ServiceStatusContextType {
    /** Whether the "service unavailable" banner is currently shown. */
    isBannerVisible: boolean;
    /** Bumped every time the alert is re-triggered, so the banner can replay its animation. */
    pulseKey: number;
    dismissBanner: () => void;
    /**
     * Call from any action that would have hit the backend. Re-shows the banner
     * (even if the user closed it) and scrolls it back into view.
     */
    reportUnavailable: () => void;
}

const ServiceStatusContext = createContext<ServiceStatusContextType | undefined>(undefined);

/**
 * Every action that calls the API is gated on this, and the banner in the
 * layout is driven by it too. Set NEXT_PUBLIC_BACKEND_AVAILABLE=true (in
 * .env.local, or in Vercel once the backend is hosted again) to enable them.
 * Defaults to false so deployments without the variable keep the banner.
 */
export const BACKEND_AVAILABLE: boolean = process.env.NEXT_PUBLIC_BACKEND_AVAILABLE === "true";

/** Styling for controls that are switched off while the backend is down. */
export const DISABLED_ACTION_CLASS = "opacity-50 cursor-not-allowed hover:opacity-50";

export const ServiceStatusProvider = ({ children }: { children: React.ReactNode }) => {
    const [isBannerVisible, setIsBannerVisible] = useState(!BACKEND_AVAILABLE);
    const [pulseKey, setPulseKey] = useState(0);

    const dismissBanner = useCallback(() => setIsBannerVisible(false), []);

    const reportUnavailable = useCallback(() => {
        setIsBannerVisible(true);
        setPulseKey((key) => key + 1);
        window.scrollTo({ top: 0, behavior: "smooth" });
    }, []);

    return (
        <ServiceStatusContext.Provider
            value={{ isBannerVisible, pulseKey, dismissBanner, reportUnavailable }}
        >
            {children}
        </ServiceStatusContext.Provider>
    );
};

export const useServiceStatus = () => {
    const context = useContext(ServiceStatusContext);
    if (context === undefined) {
        throw new Error("useServiceStatus must be used within a ServiceStatusProvider");
    }
    return context;
};
