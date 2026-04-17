// Add to astro.config.mjs: defineConfig({ redirects: { ...redirects } })
export const redirects = {
  "/industries-why-sophiies/accountants": "/industries", // industries_index_fallback
  "/industries-why-sophiies/adventure-and-experience-providers": "/industries", // industries_index_fallback
  "/industries-why-sophiies/allied-health-services": "/industries-why-sophiies/fire-services", // fuzzy_match(0.63)
  "/industries-why-sophiies/arborists": "/industries-why-sophiies/arborist", // slug_variant
  "/industries-why-sophiies/architects-and-designers": "/industries", // industries_index_fallback
  "/industries-why-sophiies/bookkeepers": "/industries", // industries_index_fallback
  "/industries-why-sophiies/car-dealerships": "/industries-why-sophiies/carpenters", // fuzzy_match(0.56)
  "/industries-why-sophiies/consultants": "/industries", // industries_index_fallback
  "/industries-why-sophiies/corporate-legal-teams": "/industries", // industries_index_fallback
  "/industries-why-sophiies/creative-professionals": "/industries-why-sophiies/professional-painters", // fuzzy_match(0.60)
  "/industries-why-sophiies/criminal-lawyers": "/industries", // industries_index_fallback
  "/industries-why-sophiies/dental-clinics": "/industries", // industries_index_fallback
  "/industries-why-sophiies/family-law-firms": "/industries", // industries_index_fallback
  "/industries-why-sophiies/financial-planners": "/industries-why-sophiies/professional-painters", // fuzzy_match(0.62)
  "/industries-why-sophiies/fleet-managers": "/industries-why-sophiies/cleaners", // fuzzy_match(0.64)
  "/industries-why-sophiies/general-practitioners": "/industries", // industries_index_fallback
  "/industries-why-sophiies/hardware-providers": "/industries", // industries_index_fallback
  "/industries-why-sophiies/holistic-health-practices": "/industries", // industries_index_fallback
  "/industries-why-sophiies/landscapers": "/industries-why-sophiies/landscaping", // slug_variant
  "/industries-why-sophiies/managed-service-providers-msps": "/industries", // industries_index_fallback
  "/industries-why-sophiies/personal-trainers": "/industries-why-sophiies/professional-painters", // fuzzy_match(0.74)
  "/industries-why-sophiies/plumbers": "/industries-why-sophiies/plumber", // slug_variant
  "/industries-why-sophiies/saas-companies": "/industries", // industries_index_fallback
  "/industries-why-sophiies/spas-and-salons": "/industries", // industries_index_fallback
  "/industries-why-sophiies/specialist-practices": "/industries", // industries_index_fallback
  "/industries-why-sophiies/specialist-services": "/industries-why-sophiies/fire-services", // fuzzy_match(0.62)
  "/industries-why-sophiies/specialists": "/industries", // industries_index_fallback
  "/industries-why-sophiies/tech-consultants": "/industries", // industries_index_fallback
  "/industries-why-sophiies/tilers": "/industries-why-sophiies/cleaners", // fuzzy_match(0.57)
  "/industries-why-sophiies/tour-operators": "/industries", // industries_index_fallback
  "/industries-why-sophiies/travel-agencies": "/industries", // industries_index_fallback
  "/industries-why-sophiies/workshops-and-garages": "/industries", // industries_index_fallback
  "/industries-why-sophiies/yoga-and-fitness-studios": "/industries", // industries_index_fallback
  "/influencer-landing": "/", // home_fallback
};
