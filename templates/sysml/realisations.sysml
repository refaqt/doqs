// Copy to <role module>/architecture/realisations.sysml.
//
// The ONLY file that may name a brand. One part def per approved brand
// design, specialising the generic part (:>) and setting its values (:>>).
// Name: <Brand><Series><Job>. Cite the library reference and the data sheet
// page for every value. The numbers below are placeholders to check.
package LinearGuideRoleRealisations {
    private import SI::*;
    private import LinearGuideRole::*;

    part def HiwinQe15Guide :> LinearGuide {
        doc /* HIWIN EGR15U rail + QEH15SAZAH block. stoq:hiwin/qeh-block. Data sheet page: to check. */
        attribute :>> railToBlockTop = 24 [mm];
        attribute :>> blockHolePitch = 26 [mm];
    }

    part def ThkSsr15xvGuide :> LinearGuide {
        doc /* THK SSR15 rail + SSR15XV block. stoq:thk/ssr-xv-block. Data sheet page: to check. */
        attribute :>> railToBlockTop = 24 [mm];
        attribute :>> blockHolePitch = 26 [mm];
    }
}
