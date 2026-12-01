// Copy to <role module>/architecture/<job>.sysml, or into the parent's file.
//
// The GENERIC part of a job. It names no brand: not in its name, not in its
// doc. Its attributes are the values our design needs from ANY part that fills
// the job. Its ports are interfaces written from OUR side.
// See doqs/docs/requirements-to-cad.md.
package LinearGuideRole {
    private import ScalarValues::*;
    private import ISQ::*;
    private import SI::*;

    port def BlockMountInterface_v1 {
        doc /*
         * A guide block screws to the bottom face of our carriage. Two screws
         * go down through the carriage into the block. The hole pitch is a
         * parameter (guide_block_hole_pitch), not a typed number.
         */
        attribute holePitch : LengthValue;
    }

    abstract part def GuideRail;
    abstract part def GuideBlock {
        port carriageMount : ~BlockMountInterface_v1;
    }

    abstract part def LinearGuide {
        doc /* Guides the carriage on the base. Two rails, four blocks. */
        attribute railToBlockTop : LengthValue;   // rail foot to block top
        attribute blockHolePitch : LengthValue;
        attribute blockLength : LengthValue;      // with the lubrication unit
        part rails : GuideRail[2];
        part blocks : GuideBlock[4];
    }
}
