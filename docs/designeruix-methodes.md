# DesignerUIX review for the inventory dashboard

Use these checks for dashboard, comparison and notebook report changes. Preserve the existing [navigation](dashboard-navigation.md), [snapshot comparison](snapshot-comparison.md) and data contracts. Review with synthetic holdings and prices; no private inventory, Steam account identifiers or authorization details in screenshots.

| Method | CKIN2 test case | Pass condition |
| --- | --- | --- |
| Microinteractions | Change an as-of date, open a saved view with an obsolete filter, or repeat a manual update when one is already pending. | Expose requested vs applied state; explain an incompatible filter reset; distinguish data being refreshed from a completed refresh. A stale or incomplete observation must not appear new, and lack of coverage must not be shown as zero value. |
| Direct-entry test | Open a historical comparison directly from a bookmarked URL without the dashboard home page. | The reader can identify both snapshot dates, active filters, coverage and valuation source. Historical quantities are visibly distinguished from current holdings. Separate observed prices, estimated values and unavailable coverage without relying on color. |
| Lean UX | Hypothesis: putting dates and coverage alongside the comparison improves interpretation versus a tooltip-only legend. | Use two static dashboards with identical synthetic data containing a missing price. Ask viewers what changed and what cannot be concluded. Record correct interpretations and errors about coverage or dates before building either variant. |

Select UI Designer for flow/layout or UX Auditor for review when accessible; otherwise run the checks manually. Include the tested URL shape, fictional data provenance, viewport, before/after if applicable, and limits of observation. Existing optional browser checks can cover reset notices, retained filters, keyboard focus and the mobile layout. This documentation does not change calculation, automate purchase or authorize deployment.
