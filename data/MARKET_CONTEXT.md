# Spare-parts management: category context

Neutral background for the synthetic data and the demo. No vendor or customer is named; metrics are generic industry benchmarks used for sizing, not claims about any product.

**The category.** Enterprise spare-parts management sits on top of the ERP (SAP) and the maintenance system (IBM Maximo). It cleans the parts master, keeps stock where it is needed, and governs how new materials are created.

**Capabilities the category covers.** Parts search across plants; bill-of-material checks that avoid new duplicates; data lifecycle management (deduplicate, enrich, track discontinuations); governed create/change/extend workflows with role-based approval; inventory optimization (reorder points and min/max from consumption, lead time and criticality); surplus redeployment or resale.

**Vocabulary.** Duplicates, obsolescence and discontinuation, surplus, criticality, cross-plant stock, a "global material" with plant-level extensions, manufacturer data carried into the ERP when a material is created. Cleansing steps: check and enrich, harmonize across systems and languages, live duplicate and end-of-life checks, match against a manufacturer reference, keep discontinuation data current.

**Benchmarks used for sizing.** About 12% duplicate material numbers, 8% obsolete stock, 25% annual carrying cost, about 20% average inventory reduction once duplicates, obsolescence and excess are handled. They feed the projection in `kpis.json` and are labelled as projections, never as results.

**How the lab uses it.** The sample organization is a two-plant specialty-chemicals manufacturer (asset-heavy, grown by acquisition). Scenes map to duplicates, obsolescence and surplus (24-month no-movement), cross-plant visibility (move before buy) and criticality-driven approval. Real manufacturer part numbers are used (SKF, FAG, NSK, John Crane, ABB, Rockwell, Festo, Flowserve, Parker, Siemens); prices, stock and plants are synthetic. UNSPSC codes are class-level and illustrative.
