import struct
import zlib

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import work
from .attachments import SIGNATURE
from .models import Attachment, Brick, Activity, Finding
from .nectar import build_id


def png(extra=b"", width=1):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag+data))
    return (SIGNATURE + chunk(b"IHDR",struct.pack(">IIBBBBB",width,1,8,6,0,0,0))
            + chunk(b"tEXt",b"key\x00metadata") + chunk(b"IDAT", zlib.compress(bytes(5)+extra)) + chunk(b"IEND", b""))


def upload(data):
    return SimpleUploadedFile("test.png", data, content_type="image/png")


class CollaborationTests(TestCase):
    def setUp(self):
        self.a, self.b = [get_user_model().objects.create_user(n) for n in ("em", "kay")]
        self.root = Brick.objects.get(pk=build_id())
        self.task = Brick.objects.create(parent=self.root,title="Compare views",criteria="Run both")
        self.client.force_login(self.a)
        self.path = f"/tasks/{self.task.pk}/act/"
        self.add = f"/tasks/{self.root.pk}/act/"
        self.payload = dict(action="split", version=self.root.version, piece_title="Alternative",
                            piece_criteria="Measure the difference.", mode="open")

    def test_branch_does_not_change_parent_or_claim_it(self):
        work.claim(self.b, self.task.pk, 1)
        self.assertEqual(self.client.post(self.add, dict(self.payload, branch=self.task.pk)).status_code,302)
        variant = self.task.branches.get()
        self.task.refresh_from_db()
        self.assertEqual((self.task.version,self.task.assignee,self.task.state), (2,self.b,"working"))
        self.assertEqual((variant.parent,variant.state,variant.assignee), (self.root,"open",None))
        work.set_archived(self.b,self.task.pk,2,removed=True)
        self.root.refresh_from_db()
        with self.assertRaises(work.WorkError):
            work.split(self.a,self.root.pk,self.root.version,[("Duplicate","check")],"open",[],branch=self.task.pk)
        self.assertEqual(self.task.branches.count(),1)

    def test_only_accepted_results_can_be_carried_across_with_permission(self):
        work.claim(self.a,self.task.pk,1)
        result = work.submit(self.a,self.task.pk,2,dict(kind="delivery",summary="Approved palette",evidence="Check it."))
        data = dict(self.payload, project="Side project", reuse=result.pk,permission="yes")
        self.assertEqual(self.client.post(self.add, data).status_code,403)
        work.review(self.b,self.task.pk,3,"accepted","I tested it.")
        self.assertEqual(self.client.post(self.add,dict(data,permission="")).status_code,403)
        self.assertEqual(self.client.post(self.add, data).status_code,302)
        copy = result.uses.get()
        self.assertEqual((copy.project,copy.creator,copy.state),("Side project",self.a,"open"))
        self.assertEqual(copy.reuse.author,self.a)
        self.assertEqual(self.task.findings.count(),1)

    def test_notes_and_catch_up_do_not_clear_other_members(self):
        work.claim(self.a,self.task.pk,1)
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(self.path,dict(action="discuss", version=2, message="Why?")).status_code,302)
        cursor = Activity.objects.latest("pk").pk
        self.task.refresh_from_db()
        self.assertEqual(self.task.version,2)
        work.discuss(self.a,self.task.pk,2,"A later message.")
        self.assertEqual(self.client.post("/caught-up/",{"through":cursor}).json()["through"], cursor)
        self.assertEqual(self.client.post("/caught-up/",{"through":cursor-1}).json()["through"], cursor)
        self.assertEqual(self.client.post("/caught-up/",{"through":cursor+7}).status_code,400)
        self.assertEqual(self.client.get("/progress/data/").json()["through"], cursor)
        self.client.force_login(self.a)
        self.assertEqual(self.client.get("/updates/").json()["through"],0)

    def test_upload_must_be_valid_and_cannot_partially_save(self):
        before = Brick.objects.count()
        for bad in (b"<svg/>", png(width=6000),png(b"extra"),png()[:-1],png()+b"<html>"):
            self.assertEqual(self.client.post(self.add,dict(self.payload,image=upload(bad))).status_code,400)
        self.assertEqual(Brick.objects.count(),before)
        self.assertEqual(self.client.post(self.add,dict(self.payload,image=upload(png()))).status_code,302)
        image = Attachment.objects.get()
        path = f"/tasks/{image.brick_id}/images/{image.pk}/"
        self.assertNotIn(b"metadata", self.client.get(path).content)
        self.assertEqual(self.client.get(path)["Content-Type"],"image/png")
        self.assertEqual(self.client.get(f"/tasks/{self.task.pk}/images/{image.pk}/").status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code,302)

    def test_proof_linked_to_exact_result(self):
        work.claim(self.a,self.task.pk,1)
        data = dict(action="submit",version=2,kind="observation",summary="Saw it",evidence="See proof.")
        self.assertEqual(self.client.post(self.path,dict(data,image=upload(b"spoof"))).status_code,400)
        self.assertFalse(Finding.objects.exists())
        self.assertEqual(self.client.post(self.path,dict(data,image=upload(png()))).status_code,302)
        self.assertEqual(Attachment.objects.get().finding, self.task.findings.get())
        self.assertNotIn("png", self.client.get("/progress/data/").content.decode())
